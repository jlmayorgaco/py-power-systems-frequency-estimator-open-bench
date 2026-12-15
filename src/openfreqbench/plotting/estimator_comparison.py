"""Aligned estimator and error curves with explicit validity gaps."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from numpy.typing import NDArray

_COLORS = ("#176b87", "#d17a22", "#6a4c93", "#25855a", "#b23a48")
_TIME_TOLERANCE_S = 1e-12


@dataclass(frozen=True)
class FrequencyTrace:
    """One frequency series with its own time base and per-sample validity mask."""

    time_s: Sequence[float] | NDArray[np.float64]
    frequency_hz: Sequence[float] | NDArray[np.float64]
    valid: Sequence[bool] | NDArray[np.bool_]

    def __post_init__(self) -> None:
        time = np.asarray(self.time_s, dtype=np.float64).copy()
        frequency = np.asarray(self.frequency_hz, dtype=np.float64).copy()
        raw_valid = np.asarray(self.valid)
        if raw_valid.dtype.kind != "b":
            raise ValueError("Trace validity must be a boolean vector")
        valid = raw_valid.copy()
        if (
            time.ndim != 1
            or time.size < 2
            or frequency.shape != time.shape
            or valid.shape != time.shape
        ):
            raise ValueError(
                "Trace time, frequency, and validity must be matching vectors",
            )
        if not np.isfinite(time).all() or np.any(np.diff(time) <= 0):
            raise ValueError("Trace time must be finite and strictly increasing")
        if not np.isfinite(frequency[valid]).all():
            raise ValueError("Valid frequency samples must be finite")
        time.setflags(write=False)
        frequency.setflags(write=False)
        valid.setflags(write=False)
        object.__setattr__(self, "time_s", time)
        object.__setattr__(self, "frequency_hz", frequency)
        object.__setattr__(self, "valid", valid)


def _build_figure(
    reference: FrequencyTrace,
    estimates: Mapping[str, FrequencyTrace],
    *,
    scenario_id: str,
    event_s: float | None,
) -> Figure:
    figure = Figure(figsize=(10.5, 6.6), layout="constrained")
    FigureCanvasAgg(figure)
    frequency_axis, error_axis = figure.subplots(
        2,
        1,
        sharex=True,
        gridspec_kw={"height_ratios": (1.1, 1.0)},
    )
    time = np.asarray(reference.time_s, dtype=np.float64)
    reference_frequency = np.asarray(reference.frequency_hz, dtype=np.float64)
    reference_valid = np.asarray(reference.valid, dtype=bool)
    reference_y = np.where(reference_valid, reference_frequency, np.nan)
    frequency_axis.plot(
        time,
        reference_y,
        color="#222222",
        linewidth=1.65,
        linestyle="--",
        label="Reference [Hz]",
        zorder=4,
    )
    for index, (name, trace) in enumerate(estimates.items()):
        color = _COLORS[index % len(_COLORS)]
        method_frequency = np.asarray(trace.frequency_hz, dtype=np.float64)
        method_valid = np.asarray(trace.valid, dtype=bool)
        method_y = np.where(method_valid, method_frequency, np.nan)
        comparable = reference_valid & method_valid
        error = np.full(time.shape, np.nan, dtype=np.float64)
        error[comparable] = (
            method_frequency[comparable] - reference_frequency[comparable]
        )
        frequency_axis.plot(
            time,
            method_y,
            color=color,
            linewidth=1.1,
            label=f"{name} [Hz] (gaps = invalid)",
        )
        error_axis.plot(
            time,
            error,
            color=color,
            linewidth=1.0,
            label=f"{name} - reference",
        )
    if event_s is not None:
        frequency_axis.axvline(
            event_s,
            color="#b23a48",
            linestyle=":",
            linewidth=1.1,
            label="Event",
        )
        error_axis.axvline(event_s, color="#b23a48", linestyle=":", linewidth=1.1)
    frequency_axis.set_title(
        f"Frequency tracking · {scenario_id}",
        loc="left",
        fontweight="bold",
    )
    frequency_axis.set_ylabel("Frequency [Hz]")
    error_axis.set_ylabel("Error [Hz]")
    error_axis.set_xlabel("Time [s]")
    error_axis.axhline(0.0, color="#606970", linewidth=0.8, linestyle="--", zorder=1)
    note = "Invalid samples are gaps; errors use only samples valid for both the estimate and reference."
    error_axis.text(
        0.99,
        0.97,
        note,
        transform=error_axis.transAxes,
        ha="right",
        va="top",
        fontsize=7.5,
    )
    for axis in (frequency_axis, error_axis):
        axis.grid(axis="y", color="#d9e0e5", linewidth=0.7)
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(labelsize=9)
        axis.legend(loc="best", frameon=False, fontsize=8)
    return figure


def plot_estimator_comparison(
    reference: FrequencyTrace,
    estimates: Mapping[str, FrequencyTrace],
    out_path: Path,
    *,
    scenario_id: str = "",
    event_s: float | None = None,
) -> Path:
    """Save aligned reference, estimates, and validity-masked errors.

    All traces are expressed in hertz on a common time base; time values may
    differ by at most 1e-12 seconds to account for stored floating point grids.
    """
    if not isinstance(reference, FrequencyTrace):
        raise TypeError("reference must be a FrequencyTrace")
    if not estimates or any(
        not isinstance(name, str) or not name.strip() for name in estimates
    ):
        raise ValueError("Expected at least one named estimator trace")
    if any(not isinstance(trace, FrequencyTrace) for trace in estimates.values()):
        raise TypeError("Every estimate must be a FrequencyTrace")
    reference_time = np.asarray(reference.time_s, dtype=np.float64)
    for trace in estimates.values():
        trace_time = np.asarray(trace.time_s, dtype=np.float64)
        if trace_time.shape != reference_time.shape or not np.allclose(
            trace_time,
            reference_time,
            rtol=0.0,
            atol=_TIME_TOLERANCE_S,
        ):
            raise ValueError(
                "Reference and estimator traces must share the same time base",
            )
    if not isinstance(scenario_id, str):
        raise TypeError("scenario_id must be a string")
    if event_s is not None and (
        not np.isfinite(event_s)
        or event_s < reference_time[0]
        or event_s > reference_time[-1]
    ):
        raise ValueError("event_s must be finite and within the trace time range")

    figure = _build_figure(
        reference,
        estimates,
        scenario_id=scenario_id,
        event_s=event_s,
    )
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        figure.savefig(output, dpi=220, bbox_inches="tight")
    finally:
        figure.clear()
    return output
