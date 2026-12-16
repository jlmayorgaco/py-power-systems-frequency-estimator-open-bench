"""Publication-style context and event-detail figure for an IBR fault trace."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.text import Text
import numpy as np
from numpy.typing import NDArray

_EVENT_COLOR = "#b23a48"
_VOLTAGE_COLOR = "#176b87"
_FREQUENCY_COLOR = "#d17a22"
_GRID_COLOR = "#d9e0e5"


def _validated_vector(
    name: str,
    values: Sequence[float] | NDArray[np.float64],
) -> NDArray[np.float64]:
    vector = np.asarray(values, dtype=np.float64)
    if vector.ndim != 1 or vector.size < 2 or not np.isfinite(vector).all():
        raise ValueError(
            f"{name} must be a finite one-dimensional array with at least two samples",
        )
    return vector


def _validate_annotation_layout(fig: Figure, annotations: Sequence[Text]) -> None:
    fig.canvas.draw()
    boxes = [
        annotation.get_window_extent().expanded(1.04, 1.12)
        for annotation in annotations
    ]
    width, height = fig.canvas.get_width_height()
    for box in boxes:
        if box.x0 < 0 or box.y0 < 0 or box.x1 > width or box.y1 > height:
            raise RuntimeError("Fault annotations extend beyond the figure canvas")
    if any(
        left.overlaps(right)
        for index, left in enumerate(boxes)
        for right in boxes[index + 1 :]
    ):
        raise RuntimeError("Fault annotations overlap")


def _build_figure(
    t_s: NDArray[np.float64],
    voltage_pu: NDArray[np.float64],
    frequency_reference_hz: NDArray[np.float64],
    *,
    event_start_s: float,
    event_end_s: float,
    scenario_id: str,
    seed: int | None,
    zoom_before_s: float,
    zoom_after_s: float,
) -> tuple[Figure, tuple[Text, ...]]:
    event_zoom_left = max(float(t_s[0]), event_start_s - zoom_before_s)
    event_zoom_right = min(float(t_s[-1]), event_start_s + zoom_after_s)
    if not event_zoom_left <= event_start_s < event_zoom_right:
        raise ValueError("Zoom window must contain the event start")

    fig = Figure(figsize=(11.2, 6.4), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(2, 2, sharex="col", sharey="row")
    full_voltage, zoom_voltage = axes[0]
    full_frequency, zoom_frequency = axes[1]
    titles = ("Full record", "Event detail")
    bounds = ((float(t_s[0]), float(t_s[-1])), (event_zoom_left, event_zoom_right))
    for column, (low, high) in enumerate(bounds):
        voltage_axis = axes[0, column]
        frequency_axis = axes[1, column]
        voltage_axis.plot(t_s, voltage_pu, color=_VOLTAGE_COLOR, linewidth=1.05)
        frequency_axis.plot(
            t_s,
            frequency_reference_hz,
            color=_FREQUENCY_COLOR,
            linewidth=1.25,
        )
        for axis in (voltage_axis, frequency_axis):
            axis.set_xlim(low, high)
            axis.axvspan(
                event_start_s,
                event_end_s,
                color=_EVENT_COLOR,
                alpha=0.09,
                zorder=0,
            )
            axis.axvline(
                event_start_s,
                color=_EVENT_COLOR,
                linewidth=1.1,
                linestyle="--",
            )
            axis.axvline(event_end_s, color=_EVENT_COLOR, linewidth=0.9, linestyle=":")
            axis.grid(True, color=_GRID_COLOR, linewidth=0.7)
            axis.spines[["top", "right"]].set_visible(False)
            axis.tick_params(labelsize=9)
        voltage_axis.set_title(titles[column], fontsize=12, fontweight="bold", pad=9)

    full_voltage.set_ylabel("Voltage [pu]", fontsize=10)
    full_frequency.set_ylabel("Frequency reference [Hz]", fontsize=10)
    full_frequency.set_xlabel("Time [s]", fontsize=10)
    zoom_frequency.set_xlabel("Time [s]", fontsize=10)
    full_voltage.set_ylim(_padded_limits(voltage_pu))
    zoom_voltage.set_ylim(_padded_limits(voltage_pu))
    full_frequency.set_ylim(_padded_limits(frequency_reference_hz))
    zoom_frequency.set_ylim(_padded_limits(frequency_reference_hz))

    seed_label = "seed unavailable" if seed is None else f"seed {seed}"
    fig.suptitle(
        f"IBR fault response · {scenario_id} · {seed_label}",
        fontsize=14,
        fontweight="bold",
    )
    annotations = (
        full_voltage.text(
            0.025,
            0.94,
            f"Fault starts {event_start_s:.3f} s",
            transform=full_voltage.transAxes,
            ha="left",
            va="top",
            fontsize=8.5,
            bbox={
                "boxstyle": "round,pad=0.28",
                "facecolor": "white",
                "edgecolor": _EVENT_COLOR,
                "alpha": 0.94,
            },
        ),
        full_voltage.text(
            0.975,
            0.94,
            f"Fault ends {event_end_s:.3f} s",
            transform=full_voltage.transAxes,
            ha="right",
            va="top",
            fontsize=8.5,
            bbox={
                "boxstyle": "round,pad=0.28",
                "facecolor": "white",
                "edgecolor": _EVENT_COLOR,
                "alpha": 0.94,
            },
        ),
        zoom_voltage.text(
            0.025,
            0.94,
            f"Event starts {event_start_s:.3f} s",
            transform=zoom_voltage.transAxes,
            ha="left",
            va="top",
            fontsize=8.5,
            bbox={
                "boxstyle": "round,pad=0.28",
                "facecolor": "white",
                "edgecolor": _EVENT_COLOR,
                "alpha": 0.94,
            },
        ),
    )
    _validate_annotation_layout(fig, annotations)
    return fig, annotations


def _padded_limits(values: NDArray[np.float64]) -> tuple[float, float]:
    low = float(np.min(values))
    high = float(np.max(values))
    margin = max((high - low) * 0.08, 0.02)
    return low - margin, high + margin


def plot_ibr_fault(
    t_s: Sequence[float] | NDArray[np.float64],
    voltage_pu: Sequence[float] | NDArray[np.float64],
    frequency_reference_hz: Sequence[float] | NDArray[np.float64],
    *,
    event_start_s: float,
    event_end_s: float,
    out_path: Path,
    scenario_id: str = "IBR_Fault_v1",
    seed: int | None = None,
    zoom_before_s: float = 0.08,
    zoom_after_s: float = 0.35,
) -> Path:
    """Save a full-context and event-detail IBR voltage/reference-frequency figure."""
    time = _validated_vector("t_s", t_s)
    voltage = _validated_vector("voltage_pu", voltage_pu)
    reference = _validated_vector("frequency_reference_hz", frequency_reference_hz)
    if voltage.shape != time.shape or reference.shape != time.shape:
        raise ValueError(
            "Time, voltage, and frequency reference arrays must have matching shapes",
        )
    if np.any(np.diff(time) <= 0):
        raise ValueError("t_s must be strictly increasing")
    if not np.isfinite(event_start_s) or not np.isfinite(event_end_s):
        raise ValueError("Fault window limits must be finite")
    if (
        event_start_s < time[0]
        or event_start_s >= event_end_s
        or event_end_s > time[-1]
    ):
        raise ValueError(
            "Fault window must satisfy t_start <= event_start < event_end <= t_end",
        )
    if (
        not np.isfinite(zoom_before_s)
        or not np.isfinite(zoom_after_s)
        or zoom_before_s <= 0
        or zoom_after_s <= 0
    ):
        raise ValueError("Zoom durations must be finite and positive")
    if not isinstance(scenario_id, str) or not scenario_id.strip():
        raise ValueError("scenario_id must be a nonempty string")
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ValueError("seed must be a nonnegative integer or None")

    fig, _ = _build_figure(
        time,
        voltage,
        reference,
        event_start_s=float(event_start_s),
        event_end_s=float(event_end_s),
        scenario_id=scenario_id,
        seed=seed,
        zoom_before_s=float(zoom_before_s),
        zoom_after_s=float(zoom_after_s),
    )
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        fig.savefig(output, dpi=220, bbox_inches="tight")
    finally:
        fig.clear()
    return output
