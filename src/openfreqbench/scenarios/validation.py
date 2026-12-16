"""Numerical consistency checks for analytic frequency and phase truth."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
from numpy.typing import ArrayLike, NDArray
import pandas as pd


@dataclass(frozen=True)
class MetricDelta:
    """Summary of a finite-difference truth comparison."""

    max_abs_delta: float | None
    rmse_delta: float | None
    n_checked: int
    n_excluded: int
    tolerance: float
    passed: bool


@dataclass(frozen=True)
class TruthValidationReport:
    """Validation result with explicit edge/event exclusions."""

    passed: bool
    metrics: dict[str, MetricDelta]
    messages: tuple[str, ...]
    windowing: str


def _delta(values: NDArray[np.float64], tolerance: float, excluded: int) -> MetricDelta:
    finite = np.isfinite(values)
    checked = values[finite]
    if checked.size == 0:
        return MetricDelta(None, None, 0, excluded, tolerance, False)
    max_abs = float(np.max(np.abs(checked)))
    rmse = float(np.sqrt(np.mean(checked**2)))
    return MetricDelta(
        max_abs,
        rmse,
        int(checked.size),
        excluded,
        tolerance,
        max_abs <= tolerance,
    )


def validate_truth(
    signal: ArrayLike,
    truth_df: pd.DataFrame,
    fs_hz: float,
    tol: float,
    *,
    edge_samples: int = 1,
) -> TruthValidationReport:
    """Compare phase differences to frequency and frequency differences to RoCoF.

    The phase-to-frequency comparison uses interval-average frequency. The
    frequency-to-RoCoF comparison uses interval-average RoCoF. This is exact for
    linear ramps and avoids a centered-difference assumption. ``edge_samples``
    intervals at both ends are excluded; event-marked intervals and intervals
    spanning a RoCoF discontinuity are also excluded. Ideal step derivatives
    are not treated as finite RoCoF values.
    """
    values = np.asarray(signal, dtype=float)
    if values.ndim == 2 and values.shape[1] == 1:
        values = values[:, 0]
    if values.ndim != 1:
        raise ValueError("signal must be a 1D array or single-column array")
    if not math.isfinite(fs_hz) or fs_hz <= 0:
        raise ValueError("fs_hz must be finite and positive")
    if not math.isfinite(tol) or tol < 0:
        raise ValueError("tol must be finite and nonnegative")
    if type(edge_samples) is not int or edge_samples < 0:
        raise ValueError("edge_samples must be a nonnegative integer")
    required = {"t", "f_true_hz", "rocof_true_hz_s", "phi_true_rad"}
    missing = sorted(required.difference(truth_df.columns))
    if missing:
        raise ValueError(f"truth_df is missing required columns: {missing}")
    n_samples = len(values)
    if len(truth_df) != n_samples or n_samples < 3:
        raise ValueError(
            "signal and truth must have the same length of at least three samples",
        )
    t = truth_df["t"].to_numpy(dtype=float)
    frequency = truth_df["f_true_hz"].to_numpy(dtype=float)
    rocof = truth_df["rocof_true_hz_s"].to_numpy(dtype=float)
    phase = truth_df["phi_true_rad"].to_numpy(dtype=float)
    if not all(np.isfinite(array).any() for array in (t, frequency, phase)):
        raise ValueError(
            "time, frequency truth, and phase truth must contain finite samples",
        )
    dt = np.diff(t)
    if np.any(~np.isfinite(dt)) or np.any(dt <= 0):
        raise ValueError("truth timestamps must be finite and strictly increasing")
    interval_tolerance = max(1e-12, tol / max(1.0, fs_hz))
    sampling_delta = np.abs(dt - 1.0 / fs_hz)
    metrics: dict[str, MetricDelta] = {
        "sampling_period_s": _delta(sampling_delta, interval_tolerance, 0),
    }

    interval_count = n_samples - 1
    usable = np.ones(interval_count, dtype=bool)
    if edge_samples:
        usable[:edge_samples] = False
        usable[max(0, interval_count - edge_samples) :] = False
    event_samples = (
        truth_df["step_event"].to_numpy(dtype=bool)
        if "step_event" in truth_df
        else np.zeros(n_samples, dtype=bool)
    )
    event_intervals = event_samples[:-1] | event_samples[1:]
    usable &= ~event_intervals

    phase_frequency = np.diff(phase) / (2.0 * np.pi * dt)
    interval_frequency = 0.5 * (frequency[:-1] + frequency[1:])
    phase_ok = usable & np.isfinite(phase_frequency) & np.isfinite(interval_frequency)
    metrics["phase_frequency_hz"] = _delta(
        (phase_frequency - interval_frequency)[phase_ok],
        tol,
        int(interval_count - phase_ok.sum()),
    )

    frequency_derivative = np.diff(frequency) / dt
    interval_rocof = 0.5 * (rocof[:-1] + rocof[1:])
    rocof_ok = usable & np.isfinite(frequency_derivative) & np.isfinite(interval_rocof)
    rocof_change_samples = (
        np.flatnonzero(
            np.isfinite(rocof[:-1])
            & np.isfinite(rocof[1:])
            & (np.abs(np.diff(rocof)) > tol),
        )
        + 1
    )
    for sample_index in rocof_change_samples:
        for interval_index in (sample_index - 1, sample_index):
            if 0 <= interval_index < interval_count:
                rocof_ok[interval_index] = False
    metrics["rocof_hz_s"] = _delta(
        (frequency_derivative - interval_rocof)[rocof_ok],
        max(tol, 1e-12),
        int(interval_count - rocof_ok.sum()),
    )

    messages = tuple(
        f"{name}: no comparable intervals after edge/event exclusions"
        for name, metric in metrics.items()
        if metric.n_checked == 0
    ) + tuple(
        f"{name}: max absolute delta {metric.max_abs_delta:g} exceeds tolerance {metric.tolerance:g}"
        for name, metric in metrics.items()
        if metric.max_abs_delta is not None and not metric.passed
    )
    return TruthValidationReport(
        passed=all(metric.passed for metric in metrics.values()),
        metrics=metrics,
        messages=messages,
        windowing=(
            f"interval finite differences; excluded {edge_samples} edge intervals at each end, "
            "step-event intervals, nonfinite truth, and intervals spanning RoCoF changes"
        ),
    )
