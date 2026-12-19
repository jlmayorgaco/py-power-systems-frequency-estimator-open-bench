"""Streaming contract and independent signal checks for backward TKEO."""

import math

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)


def scalar_trace(estimator, voltage):
    rows = [estimator.update(float(v)) for v in voltage]
    return tuple(
        np.asarray([row[i] for row in rows], dtype=dtype)
        for i, dtype in enumerate((np.float64, np.bool_, np.uint8))
    )


def block_trace(estimator, voltage, sizes):
    parts = [[], [], []]
    pos = 0
    for size in sizes:
        block = voltage[pos : pos + size]
        result = estimator.process_block(block)
        assert tuple(a.dtype for a in result) == (np.float64, np.bool_, np.uint8)
        assert all(a.shape == block.shape for a in result)
        for target, values in zip(parts, result, strict=True):
            target.append(values)
        pos += len(block)
    assert pos == len(voltage)
    return tuple(np.concatenate(part) for part in parts)


def partitions(n, size):
    if size == "random":
        rng = np.random.default_rng(410)
        result = []
        remaining = n
        while remaining:
            take = min(remaining, int(rng.integers(1, 90)))
            result.extend([0, take])
            remaining -= take
        return result
    return [0, *([size] * (n // size)), n % size, 0]


@pytest.mark.parametrize("size", [1, 2, 3, 4, 64, 257, 900, "random"])
def test_partition_invariance(size):
    t = np.arange(900) / 10_000
    voltage = np.cos(2 * np.pi * (60 * t + 3 * t**2) + 0.37)
    voltage[200:240] = 0
    voltage[410] += 2
    scalar = TKEOBackwardV1()
    expected = scalar_trace(scalar, voltage)
    streamed = TKEOBackwardV1()
    actual = block_trace(streamed, voltage, partitions(len(voltage), size))
    for a, b in zip(actual, expected, strict=True):
        np.testing.assert_array_equal(a, b)
    state = streamed.snapshot()
    assert state == scalar.snapshot()
    assert state.samples == len(voltage)
    assert state.counts == tuple(
        int(np.count_nonzero(expected[2] == i)) for i in range(5)
    )
    assert state.last_fresh == np.flatnonzero(expected[2] == 1)[-1]
    np.testing.assert_array_equal(expected[2][:3], 0)
    np.testing.assert_array_equal(expected[1], np.maximum.accumulate(expected[2] == 1))


@pytest.mark.parametrize("frequency", [40.0, 50.0, 59.3, 60.0, 70.0, 80.0])
@pytest.mark.parametrize("amplitude", [0.3, 1.0, 2.0])
def test_sinusoid_backward_normalization(frequency, amplitude):
    t = np.arange(1000) / 10_000
    voltage = amplitude * np.cos(2 * np.pi * frequency * t + 0.37)
    hz, valid, codes = scalar_trace(TKEOBackwardV1(), voltage)
    # The EMA is initialized at 60 Hz and each fresh estimate is the tone frequency.
    expected = 60.0 + (frequency - 60.0) * (1 - 0.99 ** np.arange(1, 998))
    assert valid[3:].all()
    np.testing.assert_array_equal(codes[3:], 1)
    np.testing.assert_allclose(hz[3:], expected, rtol=0, atol=2e-7)


def test_reset_and_invalid_blocks_are_atomic():
    est = TKEOBackwardV1()
    initial = est.snapshot()
    est.process_block(np.cos(np.arange(100) * 0.04))
    before = est.snapshot()
    for bad in (np.array([1.0, np.nan]), np.array([np.inf]), np.array([-np.inf])):
        with pytest.raises(ValueError):
            est.process_block(bad)
        assert est.snapshot() == before
    empty = est.process_block(np.array([], dtype=float))
    assert all(a.size == 0 for a in empty)
    assert est.snapshot() == before
    est.reset()
    assert est.snapshot() == initial
    assert est.snapshot().last_fresh is None
    assert est.snapshot().counts == (0, 0, 0, 0, 0)
    hz, valid, codes = scalar_trace(est, np.zeros(8))
    np.testing.assert_array_equal(hz, 60)
    np.testing.assert_array_equal(valid, False)
    np.testing.assert_array_equal(codes, [0, 0, 0, 2, 2, 2, 2, 2])


@pytest.mark.parametrize(
    "name",
    [
        "nominal",
        "phase_step",
        "sag",
        "off_nominal",
        "noise",
        "fast_up",
        "fast_down",
        "step",
        "composite",
    ],
)
def test_audit_records_partition_invariance(name):
    from scripts.outlier_audit import record

    _, voltage, _, _ = record(name)
    scalar = TKEOBackwardV1()
    expected = scalar_trace(scalar, voltage)
    streamed = TKEOBackwardV1()
    actual = block_trace(streamed, voltage, partitions(len(voltage), "random"))
    for a, b in zip(actual, expected, strict=True):
        np.testing.assert_array_equal(a, b)
    assert streamed.snapshot() == scalar.snapshot()
    assert np.isfinite(expected[0]).all()
    assert expected[1].any()
    assert set(np.unique(expected[2])).issubset(set(range(5)))


def test_independent_stencil_and_decisions():
    voltage = np.random.default_rng(6).normal(size=500)
    hz, valid, codes = scalar_trace(TKEOBackwardV1(), voltage)
    last = 60.0
    fresh = False
    for i in range(len(voltage)):
        if i < 3:
            code = 0
        else:
            a, b, c, d = map(float, voltage[i - 3 : i + 1])
            px = c * c - b * d
            py = (c - b) ** 2 - (b - a) * (d - c)
            if abs(px) <= 1e-10 or py < 0:
                code = 2
            else:
                arg = 1 - py / (2 * px)
                if not -1 <= arg <= 1:
                    code = 3
                else:
                    f = math.acos(arg) * 10_000 / (2 * math.pi)
                    if not 10 <= f <= 120:
                        code = 4
                    else:
                        code = 1
                        fresh = True
                        last = 0.99 * last + 0.01 * f
        assert codes[i] == code
        assert valid[i] == fresh
        assert hz[i] == pytest.approx(last, abs=1e-12)


def test_hold_after_fresh_preserves_validity_and_last_fresh():
    est = TKEOBackwardV1()
    tone = np.cos(2 * np.pi * 60 * np.arange(100) / 10_000 + 0.37)
    _, valid, codes = est.process_block(tone)
    assert valid[-1] and codes[-1] == 1
    last_fresh = est.snapshot().last_fresh
    hz, valid, codes = est.process_block(np.zeros(20))
    assert valid.all()
    assert codes[-1] == 2
    assert est.snapshot().last_fresh >= last_fresh
    assert np.isfinite(hz).all()
    for bad in (float("nan"), float("inf"), True, np.bool_(False), 1j, "1.23", b"1.23"):
        before = est.snapshot()
        with pytest.raises(ValueError):
            est.update(bad)
        assert est.snapshot() == before


def test_range_and_domain_rejections():
    t = np.arange(100) / 10_000
    est = TKEOBackwardV1()
    _, valid, codes = est.process_block(np.cos(2 * np.pi * 200 * t + 0.37))
    assert np.all(codes[3:] == 4)
    assert not valid.any()
    _, _, codes = est.process_block(np.random.default_rng(6).normal(size=500))
    assert 3 in codes


def test_invalid_or_overflowing_block_is_atomic():
    est = TKEOBackwardV1()
    est.process_block(np.ones(5))
    before = est.snapshot()
    for x in (np.ones((2, 1)), np.array([1j]), np.ma.array([1.0], mask=[True])):
        with pytest.raises(ValueError):
            est.process_block(x)
        assert est.snapshot() == before
    with pytest.raises(OverflowError):
        est.process_block(np.array([0.0, 1e308, 1e308]))
    assert est.snapshot() == before
