"""Synthetic phasor reference and explicit-time PMU report alignment."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from openfreqbench.metrics.errors import fe, rfe, tve


@dataclass(frozen=True)
class PhasorReference:
    """Synchronized complex RMS phasor reference on an explicit time grid."""

    time_s: NDArray[np.float64]
    phasor_v_rms: NDArray[np.complex128]
    frequency_hz: NDArray[np.float64]
    rocof_hz_s: NDArray[np.float64]
    voltage_base_v_rms: float
    report_rate_hz: float
    phase_convention: str = "cosine reference; positive phase rotation"
    channel_synchronization: str = "shared synthetic time base"


@dataclass(frozen=True)
class AlignedPhasorMetrics:
    """Metrics and per-report statuses, retained on the report grid."""

    represented_time_s: NDArray[np.float64]
    availability_delay_s: NDArray[np.float64]
    tve_pct: NDArray[np.float64]
    fe_hz: NDArray[np.float64]
    rfe_hz_s: NDArray[np.float64]
    comparable_mask: NDArray[np.bool_]
    status: NDArray[np.str_]
    overall_status: str


def synthetic_phasor_reference(
    *,
    report_rate_hz: float,
    duration_s: float,
    frequency_hz: float = 60.0,
    voltage_base_v_rms: float = 120.0,
    amplitude_pu: float = 1.0,
    phase0_rad: float = 0.0,
) -> PhasorReference:
    """Build a constant-frequency, complex RMS phasor truth at report rate."""
    if report_rate_hz <= 0 or duration_s <= 0:
        raise ValueError("report_rate_hz and duration_s must be positive")
    if voltage_base_v_rms <= 0 or amplitude_pu < 0 or frequency_hz <= 0:
        raise ValueError(
            "base voltage must be positive; amplitude and frequency nonnegative",
        )
    count = int(np.floor(duration_s * report_rate_hz)) + 1
    time_s = np.arange(count, dtype=float) / report_rate_hz
    magnitude = voltage_base_v_rms * amplitude_pu
    phase = phase0_rad + 2.0 * np.pi * frequency_hz * time_s
    phasor = magnitude * np.exp(1j * phase)
    return PhasorReference(
        time_s=time_s,
        phasor_v_rms=np.asarray(phasor, dtype=complex),
        frequency_hz=np.full(count, frequency_hz, dtype=float),
        rocof_hz_s=np.zeros(count, dtype=float),
        voltage_base_v_rms=float(voltage_base_v_rms),
        report_rate_hz=float(report_rate_hz),
    )


def align_phasor_reports(
    reference: PhasorReference,
    *,
    report_time_s: ArrayLike,
    represented_time_s: ArrayLike,
    estimate_phasor_v_rms: ArrayLike,
    estimate_frequency_hz: ArrayLike,
    estimate_rocof_hz_s: ArrayLike,
    report_valid_mask: ArrayLike,
    reference_valid_mask: ArrayLike | None = None,
    timestamp_tolerance_s: float = 1e-9,
) -> AlignedPhasorMetrics:
    """Align only by the declared represented time; never infer lag from error.

    ``report_time_s`` is when a result became available. ``represented_time_s``
    is the time the PMU estimate describes. Metric masks are intersected with
    finite-data and reference masks. Missing and zero-reference samples receive
    explicit statuses and retain NaN errors.
    """
    report_time = np.asarray(report_time_s, dtype=float).reshape(-1)
    represented_time = np.asarray(represented_time_s, dtype=float).reshape(-1)
    phasor = np.asarray(estimate_phasor_v_rms, dtype=complex).reshape(-1)
    frequency = np.asarray(estimate_frequency_hz, dtype=float).reshape(-1)
    rocof = np.asarray(estimate_rocof_hz_s, dtype=float).reshape(-1)
    report_valid = np.asarray(report_valid_mask, dtype=bool).reshape(-1)
    lengths = {
        len(report_time),
        len(represented_time),
        len(phasor),
        len(frequency),
        len(rocof),
        len(report_valid),
    }
    if len(lengths) != 1:
        raise ValueError(
            "All report arrays and the report mask must have identical lengths",
        )
    if not np.isfinite(timestamp_tolerance_s) or timestamp_tolerance_s < 0:
        raise ValueError("timestamp_tolerance_s must be finite and nonnegative")
    count = len(report_time)
    tve_values = np.full(count, np.nan)
    fe_values = np.full(count, np.nan)
    rfe_values = np.full(count, np.nan)
    availability_delay = report_time - represented_time
    comparable = np.zeros(count, dtype=bool)
    statuses = np.full(count, "no_matching_reference", dtype="U32")
    ref_mask = (
        np.ones(len(reference.time_s), dtype=bool)
        if reference_valid_mask is None
        else np.asarray(reference_valid_mask, dtype=bool).reshape(-1)
    )
    if len(ref_mask) != len(reference.time_s):
        raise ValueError("reference_valid_mask must match reference length")
    if count == 0:
        return AlignedPhasorMetrics(
            represented_time_s=represented_time,
            availability_delay_s=availability_delay,
            tve_pct=tve_values,
            fe_hz=fe_values,
            rfe_hz_s=rfe_values,
            comparable_mask=comparable,
            status=np.asarray([], dtype="U32"),
            overall_status="missing_report",
        )

    for index, represented_at in enumerate(represented_time):
        if not report_valid[index]:
            statuses[index] = "report_invalid"
            continue
        if not np.all(np.isfinite([report_time[index], represented_at])):
            statuses[index] = "report_missing"
            continue
        reference_index = int(np.searchsorted(reference.time_s, represented_at))
        matches = [
            candidate
            for candidate in (reference_index - 1, reference_index)
            if 0 <= candidate < len(reference.time_s)
            and abs(reference.time_s[candidate] - represented_at)
            <= timestamp_tolerance_s
        ]
        if not matches:
            continue
        ref_index = matches[0]
        if not ref_mask[ref_index]:
            statuses[index] = "reference_invalid"
            continue
        reference_phasor = reference.phasor_v_rms[ref_index]
        if not np.isfinite(reference_phasor) or reference_phasor == 0:
            statuses[index] = "zero_reference_magnitude"
            continue
        if (
            not np.isfinite(phasor[index])
            or not np.isfinite(frequency[index])
            or not np.isfinite(rocof[index])
        ):
            statuses[index] = "estimate_missing"
            continue
        tve_values[index] = float(tve(phasor[index], reference_phasor))
        fe_values[index] = float(
            fe(frequency[index], reference.frequency_hz[ref_index]),
        )
        rfe_values[index] = float(rfe(rocof[index], reference.rocof_hz_s[ref_index]))
        comparable[index] = True
        statuses[index] = "comparable"
    overall_status = "comparable" if np.any(comparable) else "no_comparable_reports"
    return AlignedPhasorMetrics(
        represented_time_s=represented_time,
        availability_delay_s=availability_delay,
        tve_pct=tve_values,
        fe_hz=fe_values,
        rfe_hz_s=rfe_values,
        comparable_mask=comparable,
        status=statuses,
        overall_status=overall_status,
    )
