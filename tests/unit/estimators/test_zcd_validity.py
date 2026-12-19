from collections import deque

import numpy as np
import pytest
from scripts.outlier_audit import record
from scripts.outlier_zcd import _events

from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)


@pytest.mark.parametrize("policy", ["legacy-v1", "measured-v1", "fresh-v1"])
def test_state_and_reset(policy):
    z = ZeroCrossingEstimator({"fs": 1200, "filter_win": 1, "validity_policy": policy})
    outputs = []
    for x in [-1] + [1] * 10 + [-1] * 10 + [0, 0, 0]:
        o = z.update(x)
        outputs.append(
            (
                o.valid,
                z.decision,
                z.last_fresh_index,
                z.age_samples,
                z.candidate_hz,
                z.crossing_sample,
                z.interval_samples,
                z.last_measured_crossing_sample,
            ),
        )
    assert outputs[0][:4] == (False, "initialized", None, None)
    assert outputs[1][1] == "initialized"
    assert outputs[11][1:7] == ("fresh", 11, 0, 60.0, 10.5, 10.0)
    assert outputs[12][1:7] == ("held", 11, 1, None, None, None)
    if policy == "fresh-v1":
        assert not outputs[12][0]
    else:
        assert outputs[12][0]
    z.reset()
    assert (z.decision, z.age_samples, z.last_measured_crossing_sample) == (
        "initialized",
        None,
        None,
    )
    with pytest.raises(AttributeError):
        z.decision = "fresh"


def test_unknown_policy():
    with pytest.raises(ValueError, match="validity_policy"):
        ZeroCrossingEstimator({"validity_policy": "unknown"})
    assert ZeroCrossingEstimator.default_config() == {"fs": 10000.0, "filter_win": 5}


@pytest.mark.parametrize("window", [1, 5, 20])
def test_legacy_matches_historical_arithmetic(window):
    rng = np.random.default_rng(42)
    voltage = np.sin(np.arange(1000) * 2 * np.pi * 59.3 / 10000) + rng.normal(
        0,
        0.1,
        1000,
    )
    z = ZeroCrossingEstimator({"filter_win": window})
    buf = deque(maxlen=window)
    previous = last_cross = 0.0
    count = 0
    first = False
    frequency = 60.0
    for x in voltage:
        buf.append(float(x))
        if len(buf) >= window:
            current = sum(buf) / len(buf)
            if (current >= 0) != (previous >= 0) and count > 0:
                denom = abs(previous) + abs(current)
                delta = abs(previous) / denom if denom > 1e-9 else 0.5
                cross = (count - 1) + delta
                if first:
                    diff = cross - last_cross
                    if diff > 1e-9:
                        candidate = 10000.0 / (2.0 * diff)
                        if 40 < candidate < 80:
                            frequency = candidate
                last_cross = cross
                first = True
            previous = current
            count += 1
        valid = (
            first
            and count > int((window - 1) / 2 + 10000 / 240)
            and 40 <= frequency <= 80
        )
        output = z.update(x)
        assert (output.frequency_hz, output.valid) == (frequency, valid)


@pytest.mark.parametrize("name", ["off_nominal", "phase_step", "phase_edge", "chatter"])
def test_reconstructed_crossings_and_masks(name):
    _, voltage, *_ = record(name)
    events, expected, _ = _events(voltage, True)
    by_index = {e["index"]: e for e in events}
    estimators = [
        ZeroCrossingEstimator({"validity_policy": p})
        for p in (
            "legacy-v1",
            "measured-v1",
            "fresh-v1",
        )
    ]
    last = None
    for i, x in enumerate(voltage):
        outputs = [z.update(x) for z in estimators]
        e = by_index.get(i)
        fresh = bool(e and e["accepted"])
        if fresh:
            last = i
        assert all(abs(o.frequency_hz - expected[i]) < 1e-8 for o in outputs)
        assert outputs[0].valid == (
            i >= 4 and i - 3 > 43 and any(ev["index"] <= i for ev in events[:1])
        )
        assert outputs[1].valid == (last is not None)
        assert outputs[2].valid == fresh
        z = estimators[1]
        assert z.last_fresh_index == last
        assert z.age_samples == (None if last is None else i - last)
        if e:
            assert z.crossing_sample == pytest.approx(e["crossing_sample"], abs=1e-10)
            if e["candidate_hz"] is not None:
                assert z.candidate_hz == pytest.approx(e["candidate_hz"], abs=1e-8)
        else:
            assert z.crossing_sample is None
        if name == "off_nominal" and i in (47, 118, 119):
            assert outputs[1].valid == (i == 119)
        if name == "phase_edge" and i == 2014:
            assert (z.decision, z.last_fresh_index, z.age_samples) == (
                "rejected",
                1951,
                63,
            )
        if name == "phase_step" and i == 2014:
            assert (z.decision, z.last_fresh_index, z.age_samples) == ("fresh", 2014, 0)


def test_exact_zero_and_dropout():
    z = ZeroCrossingEstimator(
        {"fs": 1200, "filter_win": 1, "validity_policy": "measured-v1"},
    )
    for x in [-1] + [1] * 10 + [-1] * 10:
        z.update(x)
    assert z.last_fresh_index == 11
    z.update(0)
    assert z.last_fresh_index == 21
    measured = z.last_measured_crossing_sample
    for _ in range(100):
        assert z.update(0).valid
    assert z.last_measured_crossing_sample == measured
    assert z.age_samples == 100


@pytest.mark.parametrize("policy", ["measured-v1", "fresh-v1"])
def test_invalid_input_does_not_advance_the_measurement_clock(policy):
    z = ZeroCrossingEstimator({"validity_policy": policy})
    for sample in record("off_nominal")[1][:129]:
        z.update(sample)
    state = (z.decision, z.age_samples, z.last_measured_crossing_sample)
    with pytest.raises(ValueError):
        z.update(float("nan"))
    assert state == (z.decision, z.age_samples, z.last_measured_crossing_sample)
    with pytest.raises(ValueError):
        ZeroCrossingEstimator({"validity_policy": policy, "filter_win": 0})


def test_reconfigure_rejection_preserves_previous_policy_and_clock():
    z = ZeroCrossingEstimator({"validity_policy": "measured-v1"})
    for sample in record("off_nominal")[1][:125]:
        z.update(sample)
    with pytest.raises(ValueError):
        z.reconfigure({"validity_policy": "unknown"})
    assert z.update(0.1).valid
    z.reset()
    assert z.last_fresh_index is None
