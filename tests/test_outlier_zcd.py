import json

import numpy as np
import pytest
from scripts.outlier_zcd import CHATTER_INDEX, _events, chatter, diagnose_zcd


def wave(f=60.0):
    return np.cos(2 * np.pi * f * np.arange(4001) / 10000 + 0.37)


def test_off_nominal_initialization_and_intervals():
    voltage = wave(59.3)
    events, hz, states = _events(voltage, False)
    assert events[0]["accepted"] is False
    first = events[1]["index"]
    assert np.all(hz[:first] == 60)
    assert np.all(states[:first] == 0)
    assert states[first] == 2
    assert states[first + 1] == 1
    assert hz[first] == pytest.approx(59.3, abs=1e-4)
    assert events[1]["interval_samples"] == pytest.approx(10000 / 59.3, abs=1e-4)


def test_chatter_adds_rising_crossing_without_refractory():
    voltage = wave()
    modified = chatter(voltage)
    assert np.flatnonzero(voltage != modified).tolist() == [CHATTER_INDEX]
    original, _, _ = _events(voltage, False)
    events, _, _ = _events(modified, False)
    assert len(events) == len(original) + 1
    assert any(e["index"] == CHATTER_INDEX + 1 for e in events)
    filtered, _, _ = _events(modified, True)
    baseline, _, _ = _events(voltage, True)
    assert len(filtered) == len(baseline)


def test_diagnostic_controls_and_json():
    voltage = wave(59.3)
    _, p03, _ = _events(voltage, False)
    _, registry, _ = _events(voltage, True)
    valid = np.ones(len(voltage), dtype=bool)
    result = diagnose_zcd(voltage, p03, registry, valid)
    assert result["p03"]["output_mismatch_samples"] == 0
    assert result["registry"]["output_mismatch_samples"] == 0
    assert result["registry"]["validity_mismatch_samples"] > 0
    json.dumps(result, allow_nan=False)
    corrupted = p03.copy()
    corrupted[100] = np.nan
    assert (
        diagnose_zcd(voltage, corrupted, registry, valid)["p03"][
            "output_mismatch_samples"
        ]
        == 1
    )


def test_bad_shapes():
    with pytest.raises(ValueError):
        diagnose_zcd(np.zeros(2), np.zeros(1), np.zeros(2), np.ones(2))
