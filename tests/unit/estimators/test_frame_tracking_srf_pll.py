"""Focused local checks for SRF-PLL step/ramp tracking and output limits."""

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator

FS_HZ = 10_000.0


@pytest.mark.parametrize("frequency_hz", [45.0, 65.0])
def test_srf_pll_tracks_stable_tones_across_declared_range(frequency_hz):
    t = np.arange(20_000, dtype=float) / FS_HZ
    voltage = np.sin(2 * np.pi * frequency_hz * t)
    estimator = SRFPLLEstimator(config={"fs": FS_HZ})
    outputs = [
        estimator.update(float(value), float(time)) for value, time in zip(voltage, t)
    ]
    valid = np.asarray([output.valid for output in outputs])
    estimate = np.asarray([output.frequency_hz for output in outputs])
    assert valid[-1]
    assert np.isfinite(estimate).all()
    assert np.mean(estimate[-2_000:]) == pytest.approx(frequency_hz, abs=0.5)


@pytest.mark.parametrize("step_hz", [-1.0, 1.0])
def test_srf_pll_tracks_both_frequency_step_signs(step_hz):
    t = np.arange(15_000, dtype=float) / FS_HZ
    truth = np.where(t < 0.5, 60.0, 60.0 + step_hz)
    phase = 2 * np.pi * np.r_[0.0, np.cumsum(truth[:-1]) / FS_HZ]
    voltage = np.sin(phase)
    estimate = SRFPLLEstimator(config={"fs": FS_HZ}).run(voltage)
    assert np.mean(estimate[-2_000:]) == pytest.approx(60.0 + step_hz, abs=0.25)


def test_srf_pll_tracks_linear_ramp_but_does_not_claim_rocof_output():
    t = np.arange(20_000, dtype=float) / FS_HZ
    truth = 60.0 + 2.0 * t
    phase = 2 * np.pi * np.r_[0.0, np.cumsum(truth[:-1]) / FS_HZ]
    estimator = SRFPLLEstimator(config={"fs": FS_HZ})
    outputs = [
        estimator.update(float(value), float(time))
        for value, time in zip(np.sin(phase), t)
    ]
    estimate = np.asarray([output.frequency_hz for output in outputs])
    assert np.mean(estimate[-2_000:]) == pytest.approx(np.mean(truth[-2_000:]), abs=0.3)
    assert all(np.isnan(output.rocof_hz_s) for output in outputs)
    assert isinstance(outputs[-1], EstimatorOutput)
    assert not hasattr(outputs[-1], "phasor")


def test_srf_pll_exposes_configurable_pi_gains():
    estimator = SRFPLLEstimator(config={"fs": FS_HZ, "kp": 80.0, "ki": 1200.0})
    assert estimator._kp == 80.0
    assert estimator._ki == 1200.0
