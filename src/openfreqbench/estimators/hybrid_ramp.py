"""RoCoF conditioned fusion of aligned frequency estimates."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate
from openfreqbench.estimators.hybrid_adaptive import (
    METHODS,
    estimate_snr_db,
    minimum_variance_weights,
    snr_band,
)


@dataclass(frozen=True)
class RampBandCalibration:
    """Bias coefficients and paired calibration residuals for one SNR band."""

    bias_coefficients: NDArray[np.float64]
    residuals_hz: NDArray[np.float64]
    observed_rocof_hz_s: NDArray[np.float64]


@dataclass(frozen=True)
class RampHybridEstimate:
    """Frequency fusion and its observable inputs for auditing."""

    frequency_hz: float
    uniform_frequency_hz: float
    represented_time_s: float
    estimated_snr_db: float
    band_db: int
    observed_rocof_hz_s: float
    corrected_frequencies_hz: tuple[float, ...]
    weights: tuple[float, ...]
    predicted_second_moment_hz2: float
    effective_calibration_count: float


def observed_rocof(frames: tuple[FrameTrackingEstimate, ...]) -> float:
    """Average the two available phase tracker RoCoF observations."""
    by_method = {frame.method: frame for frame in frames}
    values = [
        by_method[name].rocof_hz_s
        for name in ("SRF_PLL", "EKF_Freq")
        if name in by_method
    ]
    if len(values) != 2 or any(
        value is None or not math.isfinite(value) for value in values
    ):
        raise ValueError("finite PLL and EKF RoCoF observations are required")
    return float(np.mean([value for value in values if value is not None]))


def local_second_moment(
    band: RampBandCalibration,
    rocof_hz_s: float,
) -> tuple[NDArray[np.float64], float]:
    """Estimate a regularized residual second moment at observed RoCoF."""
    residuals = np.asarray(band.residuals_hz, dtype=float)
    rocof = np.asarray(band.observed_rocof_hz_s, dtype=float)
    if (
        residuals.ndim != 2
        or residuals.shape[1] != 3
        or rocof.shape != (len(residuals),)
        or len(residuals) < 12
        or not np.isfinite(residuals).all()
        or not np.isfinite(rocof).all()
        or not math.isfinite(rocof_hz_s)
    ):
        raise ValueError("at least 12 finite paired calibration residuals are required")
    log_weights = -0.5 * ((rocof - rocof_hz_s) / 1.0) ** 2
    weights = np.exp(log_weights - np.max(log_weights))
    weights /= np.sum(weights)
    second = residuals.T @ (residuals * weights[:, None])
    ridge = 1e-6 * float(np.trace(second)) / 3.0
    regularized = 0.9 * second + 0.1 * np.diag(np.diag(second)) + ridge * np.eye(3)
    effective_count = float(1.0 / np.dot(weights, weights))
    return regularized, effective_count


class RampHybridEstimator:
    """Fuse frequencies using only observed RoCoF, waveform and calibration."""

    def __init__(self, bands: dict[int, RampBandCalibration]) -> None:
        if set(bands) != {10, 20, 30}:
            raise ValueError("three calibrated SNR bands are required")
        for band in bands.values():
            if (
                band.bias_coefficients.shape != (3, 3)
                or not np.isfinite(band.bias_coefficients).all()
            ):
                raise ValueError("bias coefficients must be a finite 3-by-3 matrix")
            covariance, _ = local_second_moment(band, 0.0)
            minimum_variance_weights(covariance)
        self._bands = bands

    def estimate(
        self,
        frames: tuple[FrameTrackingEstimate, ...],
        samples: NDArray[np.float64],
        fs_hz: float,
    ) -> RampHybridEstimate:
        """Fuse one aligned set of frames without reference values or seeds."""
        if not math.isfinite(fs_hz) or fs_hz <= 0:
            raise ValueError("sample rate must be positive and finite")
        by_method = {frame.method: frame for frame in frames}
        if len(frames) != 3 or set(by_method) != set(METHODS):
            raise ValueError("exactly one frame from each required method is required")
        ordered = [by_method[name] for name in METHODS]
        first = ordered[0]
        if any(
            not frame.valid
            or frame.frequency_hz is None
            or not math.isfinite(frame.frequency_hz)
            or not 0 < frame.frequency_hz < fs_hz / 2
            or not math.isclose(
                frame.represented_time_s,
                first.represented_time_s,
                rel_tol=0,
                abs_tol=1e-9,
            )
            or not math.isclose(
                frame.support_start_s,
                first.support_start_s,
                rel_tol=0,
                abs_tol=1e-9,
            )
            or not math.isclose(
                frame.support_end_s,
                first.support_end_s,
                rel_tol=0,
                abs_tol=1e-9,
            )
            for frame in ordered
        ):
            raise ValueError(
                "valid aligned frames with finite frequencies are required",
            )
        values = np.asarray(samples, dtype=float)
        expected = round((first.support_end_s - first.support_start_s) * fs_hz) + 1
        if values.ndim != 1 or values.size != expected:
            raise ValueError("waveform must contain exactly the common frame support")
        frequencies = np.asarray(
            [
                float(frame.frequency_hz)
                for frame in ordered
                if frame.frequency_hz is not None
            ],
        )
        rocof = observed_rocof(frames)
        snr = estimate_snr_db(values, fs_hz, float(np.median(frequencies)))
        band_key = snr_band(snr)
        band = self._bands[band_key]
        features = np.column_stack((np.ones(3), frequencies - 60.0, np.full(3, rocof)))
        bias = np.sum(band.bias_coefficients * features, axis=1)
        corrected = frequencies - bias
        second, effective_count = local_second_moment(band, rocof)
        weights = minimum_variance_weights(second)
        return RampHybridEstimate(
            frequency_hz=float(weights @ corrected),
            uniform_frequency_hz=float(np.mean(corrected)),
            represented_time_s=float(first.represented_time_s),
            estimated_snr_db=snr,
            band_db=band_key,
            observed_rocof_hz_s=rocof,
            corrected_frequencies_hz=tuple(float(value) for value in corrected),
            weights=tuple(float(value) for value in weights),
            predicted_second_moment_hz2=float(weights @ second @ weights),
            effective_calibration_count=effective_count,
        )
