"""Experimental one-second phase fusion for smooth, 60 Hz frequency ramps."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.hybrid_adaptive import minimum_variance_weights, snr_band
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator

Vector = NDArray[np.float64]
FS_HZ = 10_000
NOMINAL_HZ = 60.0
CENTER_S = 0.74995
BLOCK_TIMES_S = (np.arange(10) + 0.5) * 0.1 - 0.5 / FS_HZ
_LOCAL_TIME = BLOCK_TIMES_S - CENTER_S


def _quadratic(phase: Vector) -> Vector:
    times = _LOCAL_TIME[-phase.size :]
    design = np.column_stack((np.ones_like(times), times, 0.5 * times**2))
    return np.asarray(np.linalg.lstsq(design, phase, rcond=None)[0], dtype=float)


def _features(phase: Vector) -> Vector:
    _, rate, slope = _quadratic(phase)
    times = _LOCAL_TIME[-phase.size :]
    return np.column_stack((np.ones_like(times), rate + slope * times, np.full_like(times, slope)))


def _frequency(phase: Vector) -> float:
    hz = float(NOMINAL_HZ + _quadratic(phase)[1])
    if not 40.0 <= hz <= 80.0:
        raise ValueError("out-of-band frequency")
    return hz


def _track(
    estimator: SRFPLLEstimator | EKFFreqEstimator,
    samples: Vector,
    times: Vector,
    spectral: Vector,
) -> tuple[Vector, float]:
    phase = np.empty_like(samples)
    for i, (value, time) in enumerate(zip(samples, times, strict=True)):
        result = estimator.update(float(value), float(time))
        if i >= 2000 and not (
            result.valid
            and math.isfinite(result.phase_rad)
            and math.isfinite(result.frequency_hz)
            and math.isfinite(result.amplitude_pu)
            and result.amplitude_pu > 0
        ):
            raise ValueError(f"invalid {estimator.NAME} sample after acquisition")
        phase[i] = result.phase_rad
    # Exactly the original final-frame quadratic derivative, in cycles/s.
    t = times[5000:] - CENTER_S
    design = np.column_stack((np.ones_like(t), t, t**2))
    final = np.linalg.lstsq(design, np.unwrap(phase[5000:]), rcond=None)[0]
    residual = np.unwrap(phase[2000:] - math.tau * NOMINAL_HZ * times[2000:]) / math.tau
    blocks = residual.reshape(8, 1000).mean(axis=1)
    if isinstance(estimator, SRFPLLEstimator):
        blocks += 0.25
    blocks -= np.rint(blocks - spectral[2:])
    if np.any(np.abs(blocks - spectral[2:]) >= 0.25):
        raise ValueError("ambiguous phase alignment")
    return blocks, float(final[1] / math.tau)


@dataclass(frozen=True)
class PhaseHistory:
    """Measured phases in cycles and two unaltered tracker controls in Hz."""

    snr_db: float
    phases: tuple[Vector, Vector, Vector]
    final_tracker_hz: tuple[float, float]


def observe(samples: Vector, *, fs_hz: float) -> PhaseHistory:
    """Measure a 10 kHz record, in FFT, PLL and EKF order, without labels."""
    values = np.asarray(samples, dtype=float)
    if fs_hz != FS_HZ or values.shape != (FS_HZ,) or not np.isfinite(values).all():
        raise ValueError("expected one second of finite voltage at 10 kHz")
    noise = float(np.mean(np.diff(values, n=2) ** 2)) / 6.0
    signal = float(np.mean(values**2)) - noise
    if noise <= 0 or signal <= 0:
        raise ValueError("nonpositive signal or noise power")
    snr = 10.0 * math.log10(signal / noise)
    snr_band(snr)
    spectrum = np.fft.rfft(values.reshape(10, 1000) * np.hanning(1000), axis=1)
    if np.any(np.abs(spectrum[:, 6]) == 0):
        raise ValueError("missing spectral reference")
    spectral = np.asarray(
        np.unwrap(np.angle(1j * spectrum[:, 6])) / math.tau,
        dtype=np.float64,
    )
    if np.any(np.abs(np.diff(spectral)) >= 0.45):
        raise ValueError("ambiguous spectral phase increment")
    times = np.arange(FS_HZ) / FS_HZ
    pll, pll_hz = _track(SRFPLLEstimator(config={"fs": fs_hz}), values, times, spectral)
    ekf, ekf_hz = _track(
        EKFFreqEstimator(config={"fs": fs_hz, "q_omega": 1.0, "r": 0.01}),
        values,
        times,
        spectral,
    )
    return PhaseHistory(snr, (spectral, pll, ekf), (pll_hz, ekf_hz))


@dataclass(frozen=True)
class PhaseBand:
    """Phase bias coefficients and joint residual second moment in cycles squared."""

    coefficients: Vector
    moment: Vector

    def __post_init__(self) -> None:
        if self.coefficients.shape != (3, 3) or not np.isfinite(self.coefficients).all():
            raise ValueError("expected finite phase calibration coefficients")
        minimum_variance_weights(self.moment)

    @classmethod
    def fit(cls, records: list[tuple[PhaseHistory, Vector]]) -> PhaseBand:
        """Calibrate one observed SNR band using reference residual phases in cycles."""
        if len(records) < 48 or len({snr_band(r.snr_db) for r, _ in records}) != 1:
            raise ValueError("need at least 48 records in one observed SNR band")
        if any(ref.shape != (10,) or not np.isfinite(ref).all() for _, ref in records):
            raise ValueError("expected ten finite reference phases per record")
        coefficients = []
        errors = []
        for index, count in enumerate((10, 8, 8)):
            design = np.vstack([_features(r.phases[index]) for r, _ in records])
            target = np.concatenate([r.phases[index] - ref[-count:] for r, ref in records])
            target -= np.rint(target)
            beta = np.linalg.lstsq(design, target, rcond=None)[0]
            coefficients.append(beta)
            errors.append((target - design @ beta).reshape(-1, count)[:, -8:].ravel())
        residual = np.column_stack(errors)
        moment = residual.T @ residual / len(residual)
        regularized = 0.7 * moment + 0.3 * np.diag(moment.diagonal())
        regularized += np.eye(3) * (1e-6 * np.trace(moment) / 3)
        return cls(np.array(coefficients), regularized)


@dataclass(frozen=True)
class PhaseEstimate:
    """One midpoint derivative, the history controls and the combination weights."""

    frequency_hz: float
    individual_hz: tuple[float, ...]
    uniform_hz: float
    weights: tuple[float, ...]
    represented_time_s: float = CENTER_S
    available_time_s: float = (FS_HZ - 1) / FS_HZ


class PhaseFusionEstimator:
    """Use spectral acquisition, then fuse block phases with band-specific weights."""

    def __init__(self, bands: dict[int, PhaseBand]) -> None:
        if set(bands) != {10, 20, 30}:
            raise ValueError("need all three calibrated SNR bands")
        self._bands = dict(bands)

    def estimate(self, samples: Vector, *, fs_hz: float) -> PhaseEstimate:
        """Estimate on a complete one-second record ending at 0.9999 s."""
        return self.fuse(observe(samples, fs_hz=fs_hz))

    def fuse(self, history: PhaseHistory) -> PhaseEstimate:
        """Score previously measured blocks without repeating either phase tracker."""
        band = self._bands[snr_band(history.snr_db)]
        weights = minimum_variance_weights(band.moment)
        corrected = []
        for phase, beta, n in zip(history.phases, band.coefficients, (10, 8, 8), strict=True):
            if phase.shape != (n,) or not np.isfinite(phase).all():
                raise ValueError("invalid block phase history")
            corrected.append(phase - _features(phase) @ beta)
        common = np.column_stack([phase[-8:] for phase in corrected])
        early = corrected[0][:2]
        return PhaseEstimate(
            _frequency(np.concatenate((early, common @ weights))),
            tuple(_frequency(phase) for phase in corrected),
            _frequency(np.concatenate((early, common.mean(axis=1)))),
            tuple(float(w) for w in weights),
        )
