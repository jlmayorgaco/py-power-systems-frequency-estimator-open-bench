"""Scientific controls for TKEO diagnostic calculations."""

import json

import numpy as np
import pytest
from scripts.outlier_tkeo import diagnose_tkeo, p03_reference, registry_reference


def test_centered_difference_normalization_on_sinusoids():
    t = np.arange(600) / 10_000
    for frequency in (50.0, 59.3, 65.0):
        voltage = np.cos(2 * np.pi * frequency * t + 0.37)
        result = registry_reference(voltage)
        np.testing.assert_allclose(result["raw"][4:], frequency, atol=2e-7)
        np.testing.assert_allclose(result["output"][170:], frequency, atol=2e-7)
        assert np.all(result["output"][:170] == 60.0)


def test_energy_hold_and_smoothing_startup():
    result = registry_reference(np.zeros(400))
    assert result["counts"]["energy_hold"] == 396
    assert result["counts"]["window_filled"] == 230
    assert np.all(result["output"] == 60)


def test_backward_difference_normalization_and_ema():
    t = np.arange(800) / 10_000
    voltage = np.cos(2 * np.pi * 55 * t + 0.37)
    result = p03_reference(voltage)
    np.testing.assert_allclose(result["raw"][3:], 55.0, atol=2e-7)
    expected = 55 + 5 * 0.99 ** np.arange(1, len(voltage) - 2)
    np.testing.assert_allclose(result["output"][3:], expected, atol=2e-7)


def test_diagnostic_uses_independent_instances():
    class BlockSensitive:
        def __init__(self):
            self.last = 60.0

        def step_vectorized(self, values):
            result = np.full(len(values), self.last)
            if len(values) > 3:
                result[:3] = 60.0
                result[3:] = 61.0
                self.last = 61.0
            return result

        def step(self, value):
            return self.step_vectorized(np.array([value]))[0]

    v = np.ones(400)
    expected = np.r_[np.full(3, 60.0), np.full(397, 61.0)]
    reference = registry_reference(v)["output"]
    result = diagnose_tkeo(BlockSensitive, v, expected, reference)
    assert result["full_vector_vs_archived_p03"]["different"] == 0
    assert result["scalar_vs_full_vector"]["different"] == 397
    assert result["block_sizes"]["64"]["vs_full"]["different"] > 0
    assert result["registry_reference_vs_archived"]["different"] == 0
    json.dumps(result, allow_nan=False)


def test_invalid_shapes_and_voltage():
    with pytest.raises(ValueError):
        diagnose_tkeo(None, np.ones(3), np.ones(2), np.ones(3))
    with pytest.raises(ValueError):
        diagnose_tkeo(None, np.array([np.nan]), np.ones(1), np.ones(1))
