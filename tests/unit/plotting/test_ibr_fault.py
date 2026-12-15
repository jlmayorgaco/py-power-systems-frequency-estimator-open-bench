"""Plot checks for the full-context and detail views of an IBR fault."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import get_type_hints

import matplotlib.pyplot as plt
import numpy as np
import pytest

from openfreqbench.plotting.ibr_fault import _build_figure, plot_ibr_fault


def _trace() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    fs = 2_000.0
    time = np.arange(round(1.6 * fs), dtype=float) / fs
    event = 0.5
    elapsed = np.maximum(time - event, 0.0)
    frequency = 60.0 - 2.0 * np.minimum(elapsed, 1.0)
    phase = 2 * np.pi * (60.0 * time - np.minimum(elapsed, 1.0) ** 2)
    active = time >= event
    amplitude = np.where(active, 0.75, 1.0)
    voltage = amplitude * np.sin(phase) + 0.15 * np.exp(-elapsed / 0.03) * active
    return time, voltage, frequency


def test_public_signature_and_saved_figure(tmp_path: Path) -> None:
    time, voltage, frequency = _trace()
    signature = inspect.signature(plot_ibr_fault)
    assert {
        "event_start_s",
        "event_end_s",
        "out_path",
        "zoom_before_s",
        "zoom_after_s",
    } <= set(
        signature.parameters,
    )
    assert get_type_hints(plot_ibr_fault)["return"] is Path

    output = plot_ibr_fault(
        time,
        voltage,
        frequency,
        event_start_s=0.5,
        event_end_s=1.5,
        out_path=tmp_path / "ibr-fault.png",
        seed=2684470948,
    )

    assert output.is_file()
    assert output.stat().st_size > 10_000


def test_annotations_fit_and_event_zoom_contains_failure_start() -> None:
    time, voltage, frequency = _trace()
    figure, annotations = _build_figure(
        time,
        voltage,
        frequency,
        event_start_s=0.5,
        event_end_s=1.5,
        scenario_id="IBR_Fault_v1",
        seed=42,
        zoom_before_s=0.08,
        zoom_after_s=0.35,
    )
    try:
        figure.canvas.draw()
        boxes = [annotation.get_window_extent() for annotation in annotations]
        width, height = figure.canvas.get_width_height()
        assert all(
            box.x0 >= 0 and box.y0 >= 0 and box.x1 <= width and box.y1 <= height
            for box in boxes
        )
        assert all(
            not left.overlaps(right)
            for index, left in enumerate(boxes)
            for right in boxes[index + 1 :]
        )
        assert figure.axes[1].get_xlim() == pytest.approx((0.42, 0.85))
        assert [axis.get_ylabel() for axis in figure.axes[:2]] == ["Voltage [pu]", ""]
        assert figure.axes[0].lines[0].get_xdata().size == time.size
        assert figure.axes[0].patches
    finally:
        plt.close(figure)


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (0.5, 0.5, "Fault window"),
        (0.5, 1.7, "Fault window"),
        (0.5, 1.5, "matching shapes"),
    ],
)
def test_invalid_fault_window_or_shape_has_clear_error(
    tmp_path: Path,
    start: float,
    end: float,
    message: str,
) -> None:
    time, voltage, frequency = _trace()
    if "matching" in message:
        voltage = voltage[:-1]
    with pytest.raises(ValueError, match=message):
        plot_ibr_fault(
            time,
            voltage,
            frequency,
            event_start_s=start,
            event_end_s=end,
            out_path=tmp_path / "invalid.png",
        )
