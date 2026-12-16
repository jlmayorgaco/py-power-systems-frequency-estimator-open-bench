"""Check the EKF phase reduction against the scalar implementation."""

import numpy as np
import pytest

from openfreqbench.runners.paired import registered_method


@pytest.mark.parametrize("phase", [0.0, np.pi / 2, np.pi, 3 * np.pi / 2])
def test_native_phase_wrap_matches_scalar(native, phase: float) -> None:
    fs = 4800.0
    t = np.arange(1200, dtype=np.float64) / fs
    voltage = np.sin(2 * np.pi * 60 * t + phase)
    voltage[500:520] *= 0.1
    saved = voltage.copy()
    estimator = registered_method("EKF_Freq").create(fs, 60.0)
    estimator.reset()
    scalar = [
        estimator.update(float(v), timestamp=float(s))
        for s, v in zip(t, voltage, strict=True)
    ]
    values, valid = native("EKF_Freq").compute(voltage, fs, 60.0)
    np.testing.assert_allclose(
        values,
        [r.frequency_hz for r in scalar],
        rtol=0,
        atol=1e-8,
    )
    np.testing.assert_array_equal(valid, [r.valid for r in scalar])
    np.testing.assert_array_equal(voltage, saved)
    assert not np.shares_memory(values, voltage)
