"""Aligned event traces for the paired panel."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib as mpl
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
import numpy as np
from numpy.typing import NDArray

from openfreqbench.reports.panel_figures import _STYLE, _save

_CASES = ("F34", "F35")
_METHODS = ("EKF", "SOGI-FLL", "TFT", "IPDFT", "Prony")
_COLORS = ("#0072b2", "#009e73", "#d55e00", "#8856a7", "#b24778")


def _load(report: Path) -> dict[str, dict[str, NDArray[np.float64]]]:
    plan = json.loads((report / "plan.json").read_text(encoding="utf-8-sig"))
    methods = [item["estimator"] for item in plan["settings"]]
    if len(methods) != len(set(methods)) or not set(_METHODS).issubset(methods):
        raise ValueError(
            "The plan must contain distinct estimators and all plotted methods",
        )
    fields = ["time_ms", "voltage_pu", "reference_hz", *methods]
    groups: dict[str, list[list[float]]] = {case: [] for case in _CASES}
    with (report / "trace.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(["case", "block", *fields]).issubset(reader.fieldnames or []):
            raise ValueError("Trace CSV is missing required columns")
        for row in reader:
            case = row["case"]
            if case not in groups or row["block"] != "0":
                raise ValueError("Expected F34 and F35, block 0 only")
            values = []
            for field in fields:
                try:
                    value = float(row[field]) if row[field].strip() else np.nan
                except ValueError as exc:
                    raise ValueError(f"Invalid trace value in {field}") from exc
                values.append(value if np.isfinite(value) else np.nan)
            groups[case].append(values)
    result = {}
    for case, rows in groups.items():
        if not rows:
            raise ValueError(f"No trace for {case}")
        data = np.asarray(rows, dtype=float)
        t = data[:, 0]
        if not np.isfinite(t).all() or np.any(np.diff(t) <= 0):
            raise ValueError(f"Time must be finite and strictly increasing for {case}")
        if t[0] > -20 + 1e-6 or t[-1] < 500 - 1e-6:
            raise ValueError(f"Trace must cover \u221220 to 500 ms for {case}")
        result[case] = {field: data[:, i] for i, field in enumerate(fields)}
    return result


def _draw(data: dict[str, dict[str, NDArray[np.float64]]]) -> Figure:
    fig = Figure(figsize=(14, 13))
    grid = fig.subplots(5, 2, sharey="row", squeeze=False)
    fig.subplots_adjust(
        left=0.085,
        right=0.98,
        bottom=0.08,
        top=0.81,
        hspace=0.23,
        wspace=0.12,
    )
    for col, case in enumerate(_CASES):
        series = data[case]
        t = series["time_ms"]
        ref = series["reference_hz"]
        voltage, frequency, error, onset, prony = grid[:, col]
        voltage.plot(t, series["voltage_pu"], color="#536575", linewidth=0.65)
        frequency.plot(t, ref, color="#202b36", linewidth=1.8, linestyle="--", zorder=5)
        for method, color in zip(_METHODS[:-1], _COLORS[:-1], strict=True):
            frequency.plot(t, series[method], color=color, linewidth=1.05, alpha=0.90)
            error.plot(t, series[method] - ref, color=color, linewidth=1.05, alpha=0.90)
            onset.plot(t, series[method] - ref, color=color, linewidth=1.05, alpha=0.90)
        prony.plot(t, series["Prony"] - ref, color=_COLORS[-1], linewidth=1.05)
        for ax in grid[:, col]:
            ax.axvline(0, color="#52606b", linestyle=":", linewidth=1.2, zorder=4)
            ax.grid(color="#dce2e7", linewidth=0.6)
            ax.set_axisbelow(True)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.margins(y=0.07)
        for ax in (error, onset, prony):
            ax.axhline(0, color="#52606b", linewidth=0.7, zorder=2)
        error.set_yscale("symlog", linthresh=0.5)
        error.set_yticks([-10, -1, 0, 1, 10], ["\u221210", "\u22121", "0", "1", "10"])
        voltage.set_title(
            f"{case}  ·  {50 if case == 'F34' else 30} dB SNR",
            loc="left",
            fontsize=12,
            weight="bold",
            pad=8,
        )
        prony.set_xlabel("Time relative to event (ms)")
        for ax in (voltage, frequency, error, prony):
            ax.set_xticks([0, 100, 200, 300, 400, 500])
            ax.set_xlim(-20, 500)
        onset.set_xlim(-20, 100)
        onset.set_xticks([0, 20, 40, 60, 80, 100])
        onset.tick_params(labelbottom=True)
        for ax in (voltage, frequency, error):
            ax.tick_params(labelbottom=False)
    grid[0, 0].set_ylabel("Voltage (p.u.)")
    grid[1, 0].set_ylabel("Frequency (Hz)")
    grid[2, 0].set_ylabel("Signed error (Hz)\nsymlog, linear ±0.5")
    grid[3, 0].set_ylabel("Onset error (Hz)\n\u221220 to 100 ms")
    grid[4, 0].set_ylabel("Prony error (Hz)")
    fig.text(0.085, 0.962, "D   Composite event traces", fontsize=19, weight="bold")
    fig.text(
        0.085,
        0.925,
        "Block 0 · phase jump, voltage sag, decaying DC and \u22122 Hz/s ramp · "
        "Dotted line marks the event",
        fontsize=11,
    )
    handles = [
        Line2D(
            [],
            [],
            color="#202b36",
            linestyle="--",
            linewidth=1.8,
            label="Reference",
        ),
    ]
    handles.extend(
        Line2D([], [], color=color, linewidth=1.6, label=method)
        for method, color in zip(_METHODS, _COLORS, strict=True)
    )
    fig.legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(0.078, 0.895),
        ncol=6,
        frameon=False,
        fontsize=10,
        handlelength=2.2,
    )
    return fig


def render_trace(report: Path) -> None:
    """Render the two aligned event traces as editable SVG and vector PDF."""
    report = Path(report)
    data = _load(report)
    folder = report / "figures"
    folder.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(_STYLE):
        _save(_draw(data), folder, "event", "Composite event traces")
