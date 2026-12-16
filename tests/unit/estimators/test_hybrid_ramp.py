"""Fast checks for ramp fusion and the synthetic record generator."""

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray
import pytest
from scripts.study_hybrid_ramp import make_record

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate
from openfreqbench.estimators.hybrid_adaptive import METHODS
from openfreqbench.estimators.hybrid_ramp import (
    RampBandCalibration,
    RampHybridEstimator,
    local_second_moment,
    observed_rocof,
)


def _band() -> RampBandCalibration:
    rocof = np.repeat(np.array([-2.0, 0.0, 2.0]), 4)
    residuals = np.tile(
        np.array([[1.0, 0.2, 0.1], [0.2, 1.0, 0.3], [0.1, 0.3, 1.0], [0.5, 0.2, 0.8]]),
        (3, 1),
    )
    residuals[rocof > 0] *= 2.0
    return RampBandCalibration(np.zeros((3, 3)), residuals, rocof)


def _frames() -> tuple[FrameTrackingEstimate, ...]:
    return tuple(
        FrameTrackingEstimate(
            method=name,
            available_time_s=0.4999,
            represented_time_s=0.24995,
            support_start_s=0.0,
            support_end_s=0.4999,
            availability_age_s=0.24995,
            phasor_v_rms=None,
            frequency_hz=f,
            rocof_hz_s=None if name == "FFTPeak" else 2.0,
            valid=True,
        )
        for name, f in zip(METHODS, (60.2, 59.9, 60.15), strict=True)
    )


def _waveform() -> NDArray[np.float64]:
    rng = np.random.default_rng(12346)
    times = np.arange(5000, dtype=float) / 10_000.0
    return np.sin(2 * np.pi * 60 * times) + rng.normal(0, np.sqrt(0.005), times.size)


def test_generator_integrates_frequency_ramp() -> None:
    seed = 12347
    times, signal = make_record(seed, 20, 0.3, 2.0)
    rng = np.random.default_rng(seed)
    phase = rng.uniform(0, 2 * np.pi)
    noise = rng.normal(0, np.sqrt(0.005), times.size)
    cycles = 60.3 * times + ((times - 0.74995) ** 2 - 0.74995**2)
    assert np.allclose(signal, np.sin(2 * np.pi * cycles + phase) + noise, atol=1e-12)
    assert np.allclose(
        np.diff(cycles) * 10_000,
        60.3 + 2 * (times[:-1] + 0.00005 - 0.74995),
    )


def test_observed_rocof_drives_bias_and_local_uncertainty() -> None:
    band = _band()
    coefficients = np.zeros((3, 3))
    coefficients[:, 2] = 0.1
    band = replace(band, bias_coefficients=coefficients)
    estimator = RampHybridEstimator({key: band for key in (10, 20, 30)})
    result = estimator.estimate(_frames(), _waveform(), 10_000.0)
    assert result.observed_rocof_hz_s == 2.0
    assert result.band_db == 20
    assert result.corrected_frequencies_hz == pytest.approx((60.0, 59.7, 59.95))
    assert sum(result.weights) == pytest.approx(1.0)
    assert result.effective_calibration_count > 1
    at_zero, _ = local_second_moment(band, 0.0)
    at_two, _ = local_second_moment(band, 2.0)
    assert np.trace(at_two) > np.trace(at_zero)


def test_missing_rocof_and_misaligned_frames_are_rejected() -> None:
    estimator = RampHybridEstimator({key: _band() for key in (10, 20, 30)})
    frames = _frames()
    with pytest.raises(ValueError, match="RoCoF"):
        observed_rocof((frames[0], replace(frames[1], rocof_hz_s=None), frames[2]))
    with pytest.raises(ValueError, match="aligned"):
        estimator.estimate(
            (replace(frames[0], represented_time_s=0.1), *frames[1:]),
            _waveform(),
            10_000.0,
        )
    with pytest.raises(ValueError, match="exactly one"):
        estimator.estimate(frames[:2], _waveform(), 10_000.0)


def test_local_second_moment_rejects_invalid_calibration() -> None:
    band = _band()
    with pytest.raises(ValueError, match="12 finite"):
        local_second_moment(replace(band, residuals_hz=band.residuals_hz[:2]), 0.0)
    with pytest.raises(ValueError, match="12 finite"):
        local_second_moment(band, float("nan"))
