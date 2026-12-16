"""Logic checks for calibrated adaptive hybrid fusion, independent of holdouts."""

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray
import pytest

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate
from openfreqbench.estimators.hybrid_adaptive import (
    METHODS,
    AdaptiveBandCalibration,
    AdaptiveHybridEstimator,
    estimate_snr_db,
    minimum_variance_weights,
    snr_band,
)


def _band() -> AdaptiveBandCalibration:
    return AdaptiveBandCalibration(np.zeros(3), np.zeros(3), np.eye(3) * 0.01)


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
            frequency_hz=freq,
            rocof_hz_s=None,
            valid=True,
        )
        for name, freq in zip(METHODS, (60.2, 59.9, 60.15), strict=True)
    )


def _waveform() -> NDArray[np.float64]:
    rng = np.random.default_rng(12345)
    times = np.arange(5000, dtype=float) / 10_000.0
    return np.sin(2 * np.pi * 60.0 * times) + rng.normal(0, np.sqrt(0.005), times.size)


def test_known_covariance_gives_simplex_weights_and_synthetic_gain() -> None:
    estimator = AdaptiveHybridEstimator({band: _band() for band in (10, 20, 30)})
    result = estimator.estimate(_frames(), _waveform(), 10_000.0)
    assert result.band_db == 20
    assert result.weights == pytest.approx((1 / 3, 1 / 3, 1 / 3))
    assert result.frequency_hz == pytest.approx((60.2 + 59.9 + 60.15) / 3)
    # This constructed cancellation verifies arithmetic, not empirical gain.
    assert abs(result.frequency_hz - 60.0) < min(
        abs(f - 60.0) for f in (60.2, 59.9, 60.15)
    )
    assert result.predicted_variance_hz2 == pytest.approx(0.01 / 3)


def test_snr_and_covariance_validation() -> None:
    assert estimate_snr_db(_waveform(), 10_000.0, 60.0) == pytest.approx(20.0, abs=0.3)
    assert [snr_band(x) for x in (5, 14.9, 15, 24.9, 25, 35)] == [
        10,
        10,
        20,
        20,
        30,
        30,
    ]
    with pytest.raises(ValueError, match="SNR"):
        snr_band(36.0)
    with pytest.raises(ValueError, match="positive definite"):
        minimum_variance_weights(np.zeros((3, 3)))
    with pytest.raises(ValueError, match="finite one-dimensional"):
        estimate_snr_db(np.array([np.nan] * 8), 10_000.0, 60.0)


def test_misaligned_invalid_and_missing_frames_are_rejected() -> None:
    estimator = AdaptiveHybridEstimator({band: _band() for band in (10, 20, 30)})
    frames = _frames()
    with pytest.raises(ValueError, match="exactly one"):
        estimator.estimate(frames[:2], _waveform(), 10_000.0)
    with pytest.raises(ValueError, match="share frequency support"):
        estimator.estimate(
            (replace(frames[0], valid=False), *frames[1:]),
            _waveform(),
            10_000.0,
        )
    with pytest.raises(ValueError, match="share frequency support"):
        estimator.estimate(
            (replace(frames[0], support_start_s=0.1), *frames[1:]),
            _waveform(),
            10_000.0,
        )
    with pytest.raises(ValueError, match="exactly the common"):
        estimator.estimate(frames, _waveform()[:-1], 10_000.0)


def test_nonnegative_solution_uses_boundary_when_covariance_requires_it() -> None:
    covariance = np.array([[1.0, 1.5, 0.1], [1.5, 3.0, 0.2], [0.1, 0.2, 2.0]])
    weights = minimum_variance_weights(covariance)
    assert np.all(weights >= 0)
    assert float(np.sum(weights)) == pytest.approx(1.0)
    assert weights[1] == pytest.approx(0.0)
