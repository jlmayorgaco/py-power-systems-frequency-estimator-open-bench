import json

import numpy as np
import pytest
from scripts.rising_crossings import DT, FS, rising


def historical(voltage):
    """Scalar reference using the historical estimator's seconds-based clock."""
    result = np.full(len(voltage), 60.0)
    last = None
    held = 60.0
    for i in range(1, len(voltage)):
        a, b = voltage[i - 1], voltage[i]
        if a <= 0 < b and abs(b - a) > 1e-15:
            time = (i - 1 + min(max(-a / (b - a), 0), 1)) * DT
            if last is not None and time - last > 1e-12:
                held = 1.0 / (time - last)
            last = time
        result[i] = held
    return result


def sine(f=60.0, phase=0.37, n=4001):
    return np.sin(2 * np.pi * f * np.arange(n) / FS + phase)


@pytest.mark.parametrize("window", [1, 5])
@pytest.mark.parametrize("refractory", [False, True])
def test_off_nominal_phase_and_hold(window, refractory):
    hz, fresh, events = rising(sine(59.3), window, refractory)
    assert events[0]["decision"] == "anchor"
    assert np.all(hz[: events[1]["index"]] == 60)
    assert fresh.sum() == len(events) - 1
    assert hz[-1] == pytest.approx(59.3, abs=0.002)
    assert all(fresh[e["index"]] == (e["decision"] == "fresh") for e in events)
    json.dumps(events, allow_nan=False)


def test_chatter_does_not_advance_anchor():
    voltage = np.cos(2 * np.pi * 60 * np.arange(4001) / FS + 0.37)
    voltage[2117] *= -1
    _, _, raw = rising(voltage)
    hz, fresh, guarded = rising(voltage, refractory=True)
    rejected = next(e for e in guarded if e["index"] == 2118)
    assert rejected["decision"] == "rejected"
    assert not fresh[2118]
    following = next(e for e in guarded if e["index"] > 2118)
    assert following["previous_accepted_sample"] == rejected["previous_accepted_sample"]
    assert following["raw_interval_samples"] < following["interval_samples"]
    assert any(e["index"] == 2118 and e["decision"] == "fresh" for e in raw)
    assert np.isfinite(hz).all()


@pytest.mark.parametrize("slope", [-500.0, 500.0])
def test_signed_fast_ramps_match_historical(slope):
    t = np.arange(4001) * DT
    voltage = np.sin(2 * np.pi * (60 * t + 0.5 * slope * t**2) + 0.2)
    expected = historical(voltage)
    hz, _, _ = rising(voltage)
    np.testing.assert_allclose(hz, expected, rtol=0, atol=1e-8)


@pytest.mark.parametrize("window", [1, 5])
def test_no_events_and_new_call_reset(window):
    rising(sine(), window, True)
    hz, fresh, events = rising(np.ones(30), window, True)
    np.testing.assert_array_equal(hz, 60)
    assert not fresh.any()
    assert events == []


def test_empty_and_invalid():
    hz, fresh, events = rising([])
    assert hz.dtype == np.float64 and fresh.dtype == np.bool_
    assert len(hz) == len(fresh) == len(events) == 0
    assert rising([1, 2], 5)[2] == []
    for bad in ([[1, 2]], [np.nan], [np.inf]):
        with pytest.raises(ValueError):
            rising(bad)
    with pytest.raises(ValueError):
        rising([0, 1], window=3)


@pytest.mark.parametrize("phase", [0, 0.37, 1.8, 3.2, 5.9])
def test_unfiltered_historical_parity(phase):
    voltage = sine(61.7, phase)
    expected = historical(voltage)
    np.testing.assert_allclose(rising(voltage)[0], expected, rtol=0, atol=1e-8)


@pytest.mark.parametrize("window", [1, 5])
def test_exact_upper_limit_is_inclusive_but_shorter_periods_are_rejected(window):
    hz, _, events = rising(sine(80.0, 0.37), window, True)
    assert all(e["decision"] == "fresh" for e in events[1:])
    assert hz[-1] == pytest.approx(80.0, abs=1e-8)
    _, _, events = rising(sine(80.0000001, 0.37), window, True)
    assert events[1]["decision"] == "rejected"


def test_guard_retains_early_glitch_and_can_lose_true_crossings():
    from scripts.crossing_study import controls, detectors, match_events

    fixtures = {name: (v, clean) for name, v, _, clean, _ in controls()}
    for key in ("early", "jump91", "step_80.1"):
        v, clean = fixtures[key]
        outputs, logs = detectors(v)
        stats = match_events(clean, logs["guard"], 0)
        assert stats["false_rejects"] >= 1
        if key == "early":
            assert stats["false_accepts"] >= 1
            assert match_events(clean, logs["both"], 2)["false_rejects"] == 0
        if key == "step_80.1":
            assert outputs["guard"].hz[-1] == pytest.approx(40.05, abs=0.001)


def test_matching_separates_double_updates_and_filter_delay():
    from scripts.crossing_study import controls, detectors, match_events

    _, v, _, clean, _ = next(row for row in controls() if row[0] == "chatter")
    _, logs = detectors(v)
    assert match_events(clean, logs["rising"], 0)["false_accepts"] == 1
    assert match_events(clean, logs["guard"], 0)["false_accepts"] == 0
    assert match_events(clean, logs["filter"], 2)[
        "median_shift_samples"
    ] == pytest.approx(2)
    for v in (np.ma.array([1.0], mask=[True]), np.array([1j])):
        with pytest.raises(ValueError):
            rising(v)
