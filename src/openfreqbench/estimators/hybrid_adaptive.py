"""Calibrated, SNR-banded covariance fusion of aligned frequency frames."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate

METHODS = ("FFTPeak", "SRF_PLL", "EKF_Freq")


@dataclass(frozen=True)
class AdaptiveBandCalibration:
    """Per-method signed bias model and regularized residual covariance."""

    bias_intercept_hz: NDArray[np.float64]
    bias_slope: NDArray[np.float64]
    covariance_hz2: NDArray[np.float64]


@dataclass(frozen=True)
class AdaptiveHybridEstimate:
    """Fused frequency with the inputs needed to audit the weighting."""

    frequency_hz: float
    represented_time_s: float
    estimated_snr_db: float
    band_db: int
    weights: tuple[float, ...]
    corrected_frequencies_hz: tuple[float, ...]
    predicted_variance_hz2: float


def snr_band(snr_db: float) -> int:
    """Return the fixed calibration band, rejecting extrapolation."""
    if not math.isfinite(snr_db) or not 5.0 <= snr_db <= 35.0:
        raise ValueError("estimated SNR must be within the calibrated 5-35 dB range")
    return 10 if snr_db < 15.0 else 20 if snr_db < 25.0 else 30


def estimate_snr_db(
    samples: NDArray[np.float64],
    fs_hz: float,
    frequency_hz: float,
) -> float:
    """Estimate sinusoidal SNR from a waveform using a sine/cosine/DC fit."""
    values = np.asarray(samples, dtype=float)
    if values.ndim != 1 or values.size < 8 or not np.isfinite(values).all():
        raise ValueError(
            "samples must be a finite one-dimensional vector of length >= 8",
        )
    if not math.isfinite(fs_hz) or fs_hz <= 0 or not 0 < frequency_hz < fs_hz / 2:
        raise ValueError("frequency and sample rate must be finite and below Nyquist")
    angle = 2.0 * np.pi * frequency_hz * np.arange(values.size) / fs_hz
    design = np.column_stack((np.cos(angle), np.sin(angle), np.ones(values.size)))
    coefficients, *_ = np.linalg.lstsq(design, values, rcond=None)
    residual = values - design @ coefficients
    noise_power = float(np.dot(residual, residual) / (values.size - 3))
    signal_power = float((coefficients[0] ** 2 + coefficients[1] ** 2) / 2.0)
    if noise_power <= 0 or signal_power <= 0:
        raise ValueError("positive signal and residual noise powers are required")
    return float(10.0 * np.log10(signal_power / noise_power))


def minimum_variance_weights(covariance: NDArray[np.float64]) -> NDArray[np.float64]:
    """Minimize variance on the simplex by enumerating active subsets."""
    matrix = np.asarray(covariance, dtype=float)
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all():
        raise ValueError("covariance must be a finite 3-by-3 matrix")
    if not np.allclose(matrix, matrix.T, rtol=1e-10, atol=1e-18):
        raise ValueError("covariance must be symmetric")
    if np.linalg.eigvalsh(matrix).min() <= 0:
        raise ValueError("covariance must be positive definite")
    best: NDArray[np.float64] | None = None
    best_variance = float("inf")
    for size in range(1, 4):
        for indices in combinations(range(3), size):
            submatrix = matrix[np.ix_(indices, indices)]
            precision_ones = np.linalg.solve(submatrix, np.ones(size))
            local = precision_ones / np.sum(precision_ones)
            if np.any(local < -1e-12):
                continue
            weights = np.zeros(3, dtype=float)
            weights[list(indices)] = np.maximum(local, 0.0)
            weights /= np.sum(weights)
            variance = float(weights @ matrix @ weights)
            if variance < best_variance:
                best, best_variance = weights, variance
    if best is None:
        raise ValueError("no feasible covariance weights")
    return best


class AdaptiveHybridEstimator:
    """Fuse aligned real estimator outputs without access to labels or seeds."""

    def __init__(
        self,
        bands: dict[int, AdaptiveBandCalibration],
        *,
        frequency_reference_hz: float = 60.0,
    ) -> None:
        if set(bands) != {10, 20, 30} or not math.isfinite(frequency_reference_hz):
            raise ValueError(
                "three calibrated bands and a finite reference are required",
            )
        for band in bands.values():
            if (
                band.bias_intercept_hz.shape != (3,)
                or band.bias_slope.shape != (3,)
                or not np.isfinite(band.bias_intercept_hz).all()
                or not np.isfinite(band.bias_slope).all()
            ):
                raise ValueError(
                    "bias coefficients must be finite three-element vectors",
                )
            minimum_variance_weights(band.covariance_hz2)
        self._bands = bands
        self._frequency_reference_hz = float(frequency_reference_hz)

    def estimate(
        self,
        frames: tuple[FrameTrackingEstimate, ...],
        samples: NDArray[np.float64],
        fs_hz: float,
    ) -> AdaptiveHybridEstimate:
        """Estimate on a common support; reject missing or misaligned inputs."""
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
                abs_tol=1e-9,
            )
            or not math.isclose(
                frame.support_start_s,
                first.support_start_s,
                abs_tol=1e-9,
            )
            or not math.isclose(frame.support_end_s, first.support_end_s, abs_tol=1e-9)
            for frame in ordered
        ):
            raise ValueError(
                "frames must be valid and share frequency support and represented time",
            )
        values = np.asarray(samples, dtype=float)
        if not math.isfinite(fs_hz) or fs_hz <= 0 or values.ndim != 1:
            raise ValueError("sample rate and waveform must be valid")
        expected = round((first.support_end_s - first.support_start_s) * fs_hz) + 1
        if values.size != expected:
            raise ValueError("waveform must contain exactly the common frame support")
        frequencies = np.asarray(
            [
                float(frame.frequency_hz)
                for frame in ordered
                if frame.frequency_hz is not None
            ],
        )
        snr = estimate_snr_db(values, fs_hz, float(np.median(frequencies)))
        band_key = snr_band(snr)
        band = self._bands[band_key]
        bias = band.bias_intercept_hz + band.bias_slope * (
            frequencies - self._frequency_reference_hz
        )
        corrected = frequencies - bias
        weights = minimum_variance_weights(band.covariance_hz2)
        return AdaptiveHybridEstimate(
            frequency_hz=float(weights @ corrected),
            represented_time_s=float(first.represented_time_s),
            estimated_snr_db=snr,
            band_db=band_key,
            weights=tuple(float(value) for value in weights),
            corrected_frequencies_hz=tuple(float(value) for value in corrected),
            predicted_variance_hz2=float(weights @ band.covariance_hz2 @ weights),
        )
