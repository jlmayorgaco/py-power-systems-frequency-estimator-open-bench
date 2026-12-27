"""End-to-end C++ conformance on generated inputs, including P03 edge cases."""

from importlib import import_module
import os
from pathlib import Path

import numpy as np
import pytest

from openfreqbench.application.panel_signals import generate

pytest.importorskip("numba")
core = import_module("scripts.subspace337")
build = import_module("scripts.build338")


@pytest.fixture(scope="module")
def native(tmp_path_factory):
    compiler = os.environ.get("SUBSPACE337_COMPILER")
    if not compiler:
        pytest.skip("Set SUBSPACE337_COMPILER to Zig or a C++ compiler")
    return core.Native(
        build.compile_native(tmp_path_factory.mktemp("ofb"), Path(compiler)),
    )


def run(native, name, x, boundaries=()):
    n = core.control.subspace244.SIZES[name]
    data = np.pad(x, (n - 1, 0))
    pieces = []
    i = 0
    last = np.nan
    for j in (*boundaries, len(x)):
        chunk, flags = native.chunk(name, data[i : j + n - 1], i, last)
        pieces.append((chunk, flags))
        last = chunk[-1]
        i = j
    return tuple(np.concatenate(parts) for parts in zip(*pieces, strict=True))


@pytest.mark.parametrize(
    "name,first",
    [("prony", 339), ("esprit", 169), ("koopman", 90)],
)
def test_absolute_clock_and_exact_chunk_resume(native, name, first):
    x = generate("F01", 0)[1][:3040]
    actual, flags = run(native, name, x)
    y, split = run(
        native,
        name,
        x,
        (1, 89, 90, 91, 168, 169, 170, 338, 339, 340, 2999, 3000, 3001),
    )
    np.testing.assert_array_equal(actual, y)
    np.testing.assert_array_equal(flags, split)
    assert np.flatnonzero(np.isfinite(y))[0] == first
    assert np.all(np.flatnonzero(flags) % 10 == (0 if name == "koopman" else 9))


@pytest.mark.parametrize(
    "case,block,end",
    [
        ("F26", 48, 3019),
        ("F26", 25, 3029),
        ("F33", 0, 3029),
        ("F19", 0, 3089),
    ],
)
def test_competing_poles_against_direct_svd(native, case, block, end):
    x = generate(case, block)[1][end - 332 : end + 1]
    h = np.lib.stride_tricks.sliding_window_view(x, 168).copy()
    u, s, _ = np.linalg.svd(h, full_matrices=False)
    keep = max(2, min(4, int(np.count_nonzero(s > s[0] * 1e-6))))
    z = np.linalg.lstsq(u[:-1, :keep], u[1:, :keep], rcond=1e-6)[0]
    roots = np.linalg.eigvals(z.astype(complex))
    candidates = [(abs(r), np.angle(r) / (2 * np.pi * 1e-4)) for r in roots]
    expected = max((a, f) for a, f in candidates if 0.5 <= a <= 1.5 and 10 <= f <= 120)[
        1
    ]
    output, flags = native.chunk("prony", x, end, np.nan)
    assert flags[0] in (1, 2)
    assert output[0] == pytest.approx(expected, rel=1e-10, abs=1e-8)


def test_repeated_singular_cut_and_extreme_scale(native):
    x = generate("N03", 0)[1][7:340]
    y, flags = native.chunk("prony", x, 339, np.nan)
    assert flags[0] == 4 and np.isnan(y[0])
    x = np.sin(np.arange(333) * 2 * np.pi * 60 / 10000) * 1e-190
    y, flags = native.chunk("prony", x, 339, np.nan)
    assert flags[0] == 3
    assert y[0] == pytest.approx(60, abs=1e-8)


def test_malformed_chunk_is_rejected(native):
    for v in (
        np.zeros(333, dtype="f4"),
        np.ones(333),
        np.full(333, np.inf),
        np.ma.array(np.zeros(333)),
        np.zeros(332),
        np.zeros(333)[::-1],
    ):
        with pytest.raises(ValueError):
            native.chunk("prony", v, 0, np.nan)


def test_rejected_esprit_update_after_historical_recheck(monkeypatch):
    class MockCore:
        def chunk(self, name, values, offset, last):
            if len(values) == 167:
                return np.array([last]), np.array([2], dtype=np.uint8)
            flags = np.zeros(11, dtype=np.uint8)
            flags[0], flags[-1] = 3, 2
            return np.full(11, 59.0), flags

    monkeypatch.setattr(core.control, "original", lambda *args: 61.0)
    core.control._diagnostics.reset()
    estimator = core.Replay("esprit", MockCore())
    estimator.offset = 169
    np.testing.assert_array_equal(
        estimator.step_vectorized(np.ones(11)),
        np.full(11, 61.0),
    )
