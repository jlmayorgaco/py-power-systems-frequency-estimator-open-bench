"""Opt-in start options of the Kalman filters (#341)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f1_kalman._start import CycleRMS
from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000
FILTERS = ("UKF", "CKF", "EKF_Freq", "Adaptive_EKF", "RAEKF")
KEYS = ("nominal_hz", "initial_hz", "floor_policy", "amplitude_policy")
OPTIONS: tuple[dict[str, Any], ...] = (
    {"nominal_hz": 50.0},
    {"initial_hz": 45.0},
    {"nominal_hz": 50.0, "floor_policy": "nominal-scaled-v1"},
    {"amplitude_policy": "rms-start-v1"},
    {
        "nominal_hz": 50.0,
        "initial_hz": 58.0,
        "floor_policy": "nominal-scaled-v1",
        "amplitude_policy": "rms-start-v1",
    },
)


def tone(hz: float = 59.5, peak: float = 0.8, phase: float = 1.9, n: int = 1200) -> Any:
    return peak * np.sin(2 * np.pi * hz * np.arange(n) / FS + phase)


def outputs(est: Any, v: Any) -> Any:
    rows = []
    for i, x in enumerate(v):
        o = est.update(float(x), i / FS)
        rows.append((o.frequency_hz, o.valid, o.phase_rad, o.amplitude_pu))
    return np.array(rows, dtype=float)


def build(method: str, **config: Any) -> Any:
    return EstimatorRegistry.build(method, {"fs": float(FS), **config})


@pytest.mark.parametrize("method", FILTERS)
def test_explicit_defaults_equal_the_omitted_ones(method: str) -> None:
    explicit = {
        "nominal_hz": 60.0,
        "initial_hz": 60.0,
        "floor_policy": "legacy-v1",
        "amplitude_policy": "legacy-v1",
    }
    a, b = outputs(build(method), tone()), outputs(build(method, **explicit), tone())
    assert a.tobytes() == b.tobytes()


@pytest.mark.parametrize("method", FILTERS)
def test_options_stay_out_of_the_defaults_and_the_tuning_grid(method: str) -> None:
    cls = EstimatorRegistry.get(method)
    assert not set(KEYS) & set(cls.default_config())
    assert not set(KEYS) & {p.name for p in cls.tuning_spec().params}


@pytest.mark.parametrize("method", FILTERS)
@pytest.mark.parametrize("option", OPTIONS)
def test_reset_repeats_the_first_run(method: str, option: dict[str, Any]) -> None:
    est = build(method, **option)
    first = outputs(est, tone())
    outputs(est, tone(71.0, 1.2, 0.3, 137))  # Leaves a partly filled cycle.
    est.reset()
    assert outputs(est, tone()).tobytes() == first.tobytes()


@pytest.mark.parametrize("method", FILTERS)
def test_reconfigure_restores_the_shipped_filter(method: str) -> None:
    est = build(method, **OPTIONS[-1])
    outputs(est, tone())
    est.reconfigure(
        {
            "nominal_hz": 60.0,
            "initial_hz": 60.0,
            "floor_policy": "legacy-v1",
            "amplitude_policy": "legacy-v1",
        },
    )
    assert outputs(est, tone()).tobytes() == outputs(build(method), tone()).tobytes()


@pytest.mark.parametrize("method", FILTERS)
def test_nominal_moves_the_mask_and_initial_only_the_state(method: str) -> None:
    v = tone(49.5)
    shipped = outputs(build(method), v)
    moved = outputs(build(method, nominal_hz=50.0, initial_hz=60.0), v)
    # Only the startup mask differs: 400 samples in place of 333.
    np.testing.assert_array_equal(np.delete(moved, 1, 1), np.delete(shipped, 1, 1))
    assert build(method, nominal_hz=50.0).structural_latency_samples() == 400
    assert not moved[:400, 1].any()
    est = build(method, nominal_hz=50.0)
    assert est._x[1] == 2 * math.pi * 50.0
    assert build(method, initial_hz=45.0)._x[1] == 2 * math.pi * 45.0


@pytest.mark.parametrize("method", FILTERS)
@pytest.mark.parametrize(
    ("nominal", "policy", "floor"),
    [
        (60.0, "legacy-v1", 20.0),
        (50.0, "legacy-v1", 20.0),
        (60.0, "nominal-scaled-v1", 30.0),
        (50.0, "nominal-scaled-v1", 25.0),
    ],
)
def test_floor_clips_the_internal_frequency(
    method: str,
    nominal: float,
    policy: str,
    floor: float,
) -> None:
    est = build(method, nominal_hz=nominal, floor_policy=policy)
    est._x[1] = 2 * math.pi * 1.0
    est._P = np.eye(2) * 1e-9
    assert est.update(0.0).frequency_hz == pytest.approx(floor, abs=1e-9)


@pytest.mark.parametrize("method", FILTERS)
@pytest.mark.parametrize("nominal", [50.0, 60.0])
def test_rms_start_holds_one_cycle_then_uses_past_samples(
    method: str,
    nominal: float,
) -> None:
    est, v = build(method, nominal_hz=nominal, amplitude_policy="rms-start-v1"), tone()
    length = round(FS / nominal)
    before = est._P.copy()
    held = outputs(est, v[:length])
    assert (held[:, 0] == nominal).all()
    assert not held[:, 1].any()
    np.testing.assert_array_equal(est._P, before)
    after = outputs(est, v[length:])[:, 3]
    expected = [
        math.sqrt(2 * np.mean(v[n - length : n] ** 2)) for n in range(length, len(v))
    ]
    np.testing.assert_allclose(after, expected, rtol=1e-12)


@pytest.mark.parametrize("method", FILTERS)
def test_rms_start_is_causal(method: str) -> None:
    v = tone()
    changed = np.r_[v[:700], 3 * v[700:]]
    a, b = (
        outputs(build(method, amplitude_policy="rms-start-v1"), x)[:700]
        for x in (v, changed)
    )
    assert a.tobytes() == b.tobytes()


def test_cycle_rms_keeps_nan_until_it_leaves_and_has_a_lower_bound() -> None:
    cycle = CycleRMS(3)
    assert [cycle.before(x) for x in (0.0, math.nan, 0.0)] == [None] * 3
    later = [cycle.before(0.0) for _ in range(3)]
    np.testing.assert_array_equal(np.array(later, dtype=float), [np.nan, np.nan, 1e-3])


@pytest.mark.parametrize("method", FILTERS)
@pytest.mark.parametrize(
    ("option", "message"),
    [
        ({"floor_policy": "fixed"}, "floor_policy"),
        ({"amplitude_policy": "rms"}, "amplitude_policy"),
        ({"nominal_hz": 39.9}, "nominal_hz between"),
        ({"nominal_hz": math.nan}, "nominal_hz between"),
        ({"initial_hz": 80.1}, "initial_hz between"),
    ],
)
def test_invalid_options_raise(
    method: str,
    option: dict[str, Any],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        build(method, **option)


@pytest.mark.parametrize("nominal", [50.0, 60.0, 70.0, 79.0, 80.0])
@pytest.mark.parametrize("method", FILTERS)
def test_a_filter_held_at_the_scaled_floor_is_never_valid(
    method: str,
    nominal: float,
) -> None:
    """Found in review: at 80 Hz the floor was 40 Hz, inside the validity band."""
    est = build(method, nominal_hz=nominal, floor_policy="nominal-scaled-v1")
    assert est._start.floor_hz == min(nominal / 2, 30.0)
    out = outputs(est, tone(30.0, 1.0, 0.3, 4000))[2000:]
    assert not out[:, 1].any()
    assert (out[:, 0] < 40.0).all()


@pytest.mark.parametrize("seed", [14, 20, 26])
def test_a_lock_after_silence_at_80_hz_is_lost_but_not_valid(seed: int) -> None:
    """The three draws of the review. The record is still lost, now with valid=False."""
    rng = np.random.default_rng([31, seed])
    rng.uniform(-2, 2)
    peak = rng.uniform(0.65, 1.25)
    v = tone(78.0, peak, rng.uniform(0, 6.283), 8000)
    v += rng.normal(0, peak / 141.4, 8000)
    v[:1000] = 0.0
    est = build(
        "UKF",
        nominal_hz=80.0,
        floor_policy="nominal-scaled-v1",
        amplitude_policy="rms-start-v1",
    )
    out = outputs(est, v)[5000:]
    assert out[:, 0].max() < 30.1
    assert not out[:, 1].any()


@pytest.mark.parametrize("method", FILTERS)
@pytest.mark.parametrize("hz", [22.0, 27.0])
def test_scaled_floor_no_longer_follows_tones_below_it(method: str, hz: float) -> None:
    """A stated cost: the internal frequency stays at 30 Hz, with valid=False."""
    est = build(method, floor_policy="nominal-scaled-v1")
    out = outputs(est, tone(hz, 1.0, 0.3, 6000))[4000:]
    assert np.median(out[:, 0]) == pytest.approx(30.0, abs=1e-6)
    assert not out[:, 1].any()


@pytest.mark.parametrize("method", FILTERS)
def test_rms_start_needs_four_samples_per_cycle(method: str) -> None:
    config = {"nominal_hz": 50.0, "amplitude_policy": "rms-start-v1"}
    for fs in (10.0, 170.0):
        with pytest.raises(ValueError, match="4 samples per nominal cycle"):
            build(method, **config, fs=fs)
    assert build(method, **config, fs=200.0)._start.cycle._length == 4
    build(method, nominal_hz=50.0, fs=10.0)  # Only the RMS window needs them.
