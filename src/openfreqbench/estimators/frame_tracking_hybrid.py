"""Uncertainty-weighted fusion for calibrated frame-frequency estimates."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class CalibratedFrequencyCandidate:
    """One frame frequency plus calibration uncertainty and frame-local SNR.

    ``variance_at_reference_snr_hz2`` must come from independent validation
    for this method. ``snr_db`` must describe this candidate's input frame.
    """

    method: str
    frequency_hz: float
    variance_at_reference_snr_hz2: float
    snr_db: float
    time_s: float
    valid: bool = True


@dataclass(frozen=True)
class HybridFrequencyEstimate:
    """Fused frequency and auditable normalized reliability weights."""

    frequency_hz: float | None
    nominal_independent_uncertainty_hz: float | None
    time_s: float
    method_weights: dict[str, float]
    valid_methods: tuple[str, ...]
    valid: bool
    uncertainty_assumes_independent_errors: bool = True


def blend_calibrated_frequencies(
    candidates: tuple[CalibratedFrequencyCandidate, ...],
    *,
    reference_snr_db: float = 20.0,
) -> HybridFrequencyEstimate:
    """Fuse aligned estimates by inverse calibrated variance adjusted for SNR.

    The variance scaling assumes estimator error variance is inversely
    proportional to linear SNR near the calibration point. This assumption
    and the input calibration are explicit; this function does not infer them
    from truth or silently substitute values when calibration is absent.
    """
    if not candidates:
        raise ValueError("at least one candidate is required")
    if not math.isfinite(reference_snr_db):
        raise ValueError("reference_snr_db must be finite")
    if len({candidate.method for candidate in candidates}) != len(candidates):
        raise ValueError("candidate method names must be unique")
    times = [candidate.time_s for candidate in candidates]
    if not all(math.isfinite(value) for value in times) or not np.allclose(
        times,
        times[0],
        rtol=0.0,
        atol=1e-9,
    ):
        raise ValueError(
            "candidate estimates must have the same finite represented time",
        )
    for candidate in candidates:
        if not candidate.method.strip():
            raise ValueError("method names must not be empty")
        if not math.isfinite(candidate.frequency_hz):
            raise ValueError("frequency values must be finite")
        if not math.isfinite(candidate.variance_at_reference_snr_hz2) or (
            candidate.variance_at_reference_snr_hz2 <= 0
        ):
            raise ValueError(
                "calibrated frequency variances must be positive and finite",
            )
        if not math.isfinite(candidate.snr_db):
            raise ValueError("candidate SNR values must be finite")
    active = [candidate for candidate in candidates if candidate.valid]
    if not active:
        return HybridFrequencyEstimate(
            frequency_hz=None,
            nominal_independent_uncertainty_hz=None,
            time_s=times[0],
            method_weights={},
            valid_methods=(),
            valid=False,
        )
    log_weights = np.asarray(
        [
            (candidate.snr_db - reference_snr_db) * math.log(10.0) / 10.0
            - math.log(candidate.variance_at_reference_snr_hz2)
            for candidate in active
        ],
        dtype=float,
    )
    scaled = np.exp(log_weights - float(np.max(log_weights)))
    normalized = scaled / np.sum(scaled)
    frequency = float(
        np.dot(
            normalized,
            np.asarray([candidate.frequency_hz for candidate in active]),
        ),
    )
    log_total_precision = float(np.max(log_weights) + np.log(np.sum(scaled)))
    uncertainty = float(np.exp(-0.5 * log_total_precision))
    return HybridFrequencyEstimate(
        frequency_hz=frequency,
        nominal_independent_uncertainty_hz=uncertainty,
        time_s=times[0],
        method_weights={
            candidate.method: float(weight)
            for candidate, weight in zip(active, normalized, strict=True)
        },
        valid_methods=tuple(candidate.method for candidate in active),
        valid=True,
    )
