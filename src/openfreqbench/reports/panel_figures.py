"""Publication figures for the paired panel. All input values are in mHz."""

from __future__ import annotations

import csv
from itertools import combinations
import json
import math
from pathlib import Path
from typing import Any

import matplotlib as mpl
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LogNorm
from matplotlib.figure import Figure
from matplotlib.patches import Patch
import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.panel_signals import CONDITIONS

_CASES = tuple(f"F{i:02}" for i in range(1, 41))
_NOISE = ("F34", "N01", "N02", "N03")
_RING = tuple(f"F{i:02}" for i in range(26, 31))
_MISSING = "#d4d8dc"
_INK = "#253443"
_STYLE: dict[Any, Any] = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "text.color": _INK,
    "axes.labelcolor": _INK,
    "axes.edgecolor": _INK,
    "xtick.color": _INK,
    "ytick.color": _INK,
    "svg.fonttype": "none",
    "svg.hashsalt": "openfreqbench-panel-209",
    "pdf.fonttype": 42,
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
}


def _number(value: Any) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return math.nan
    return n if math.isfinite(n) and n >= 0 else math.nan


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _methods(report: Path, rows: list[dict[str, str]]) -> list[str]:
    for path in (report / "plan.json", report.parent / "run" / "plan.json"):
        if path.is_file():
            plan = json.loads(path.read_text(encoding="utf-8"))
            return [item["estimator"] for item in plan["settings"]]
    return sorted({row["estimator"] for row in rows})


def _case_label(case: str) -> str:
    condition = CONDITIONS[case]
    value = condition.value
    if condition.family == "Ringdown":
        return f"{case}  Ringdown {condition.db} dB"
    if condition.family == "Composite":
        return f"{case}  Composite {value} ({condition.db} dB)"
    units = {"Ramp": " Hz/s", "Magnitude": "%", "Phase": "°", "Harmonics": "%"}
    if condition.family in units:
        return f"{case}  {condition.family} {value}{units[condition.family]}"
    if condition.family in ("Modulation", "Interference", "Step"):
        return f"{case}  {condition.family} {value}"
    return f"{case}  {condition.family}"


def _matrix(
    cases: tuple[str, ...],
    methods: list[str],
    cells: dict[tuple[str, str], float],
) -> NDArray[np.float64]:
    return np.asarray(
        [[cells.get((case, method), math.nan) for method in methods] for case in cases],
        dtype=float,
    )


def _scale(matrices: list[NDArray[np.float64]]) -> tuple[LogNorm, Any]:
    positive = np.concatenate([a[np.isfinite(a) & (a > 0)] for a in matrices])
    if positive.size:
        low = 10.0 ** math.floor(math.log10(float(np.min(positive))))
        high = 10.0 ** math.ceil(math.log10(float(np.max(positive))))
        if low == high:
            high = low * 10
    else:
        low, high = 1.0, 10.0
    cmap = mpl.colormaps["viridis"].with_extremes(bad=_MISSING)
    return LogNorm(low, high), cmap


def _heat(ax: Any, data: NDArray[np.float64], norm: LogNorm, cmap: Any) -> Any:
    # Separate zero and missing values from the positive logarithmic scale.
    plotted = np.ma.masked_where(~np.isfinite(data) | (data <= 0), data)
    image = ax.imshow(
        plotted,
        aspect="auto",
        interpolation="nearest",
        norm=norm,
        cmap=cmap,
    )
    for row, col in zip(*np.where(~np.isfinite(data) | (data == 0))):
        zero = data[row, col] == 0
        ax.add_patch(
            mpl.patches.Rectangle(
                (col - 0.5, row - 0.5),
                1,
                1,
                facecolor="white" if zero else _MISSING,
                edgecolor="none",
                zorder=2,
            ),
        )
        ax.text(
            col,
            row,
            "0" if zero else "\u00d7",
            ha="center",
            va="center",
            fontsize=7,
            color=_INK,
            zorder=3,
        )
    ax.set_xticks(np.arange(data.shape[1] + 1) - 0.5, minor=True)
    ax.set_yticks(np.arange(data.shape[0] + 1) - 0.5, minor=True)
    ax.grid(which="minor", color="white", linewidth=0.45)
    ax.tick_params(which="minor", length=0)
    ax.tick_params(which="major", length=0, pad=5)
    for spine in ax.spines.values():
        spine.set_visible(False)
    return image


def _save(fig: Figure, folder: Path, name: str, title: str) -> None:
    FigureCanvasAgg(fig)
    fig.savefig(
        folder / f"{name}.svg",
        metadata={"Title": title, "Date": None},
        bbox_inches="tight",
        pad_inches=0.15,
    )
    fig.savefig(
        folder / f"{name}.pdf",
        metadata={
            "Title": title,
            "Creator": "OpenFreqBench",
            "CreationDate": None,
            "ModDate": None,
        },
        bbox_inches="tight",
        pad_inches=0.15,
    )


def _legend(fig: Figure, y: float) -> None:
    fig.legend(
        handles=[
            Patch(facecolor="white", edgecolor="#87939d", label="0 mHz"),
            Patch(facecolor=_MISSING, edgecolor="none", label="\u00d7  Missing"),
        ],
        loc="lower left",
        bbox_to_anchor=(0.02, y),
        ncol=2,
        frameon=False,
        fontsize=9,
        handlelength=1.4,
    )


def _atlas(
    folder: Path,
    methods: list[str],
    cells: dict[tuple[str, str], float],
) -> None:
    data = _matrix(_CASES, methods, cells)
    norm, cmap = _scale([data])
    fig = Figure(figsize=(15.5, 15.2))
    ax = fig.add_axes((0.205, 0.139, 0.77, 0.786))
    image = _heat(ax, data, norm, cmap)
    ax.set_yticks(range(len(_CASES)), [_case_label(c) for c in _CASES], fontsize=9)
    ax.set_xticks(
        range(len(methods)),
        methods,
        rotation=55,
        ha="right",
        rotation_mode="anchor",
        fontsize=9,
    )
    for boundary in (9, 16, 19, 22, 25, 30, 31, 32, 33):
        ax.axhline(boundary - 0.5, color="white", linewidth=1.5)
    fig.text(0.02, 0.97, "A   Post-event error atlas", fontsize=19, weight="bold")
    fig.text(
        0.02,
        0.946,
        "Mean block RMSE on shared support · 60 paired blocks",
        fontsize=11,
    )
    cax = fig.add_axes((0.42, 0.038, 0.43, 0.012))
    fig.colorbar(
        image,
        cax=cax,
        orientation="horizontal",
        label="Post-event RMSE (mHz, log scale)",
    )
    _legend(fig, 0.015)
    _save(fig, folder, "atlas", "Post-event error atlas")


def _noise(
    folder: Path,
    methods: list[str],
    cells: dict[tuple[str, str], float],
) -> None:
    # Transpose to put estimators on the shared vertical axis.
    noise = _matrix(_NOISE, methods, cells).T
    ring = _matrix(_RING, methods, cells).T
    norm, cmap = _scale([noise, ring])
    fig = Figure(figsize=(13, 8.3))
    left = fig.add_axes((0.23, 0.19, 0.31, 0.66))
    right = fig.add_axes((0.62, 0.19, 0.35, 0.66))
    image = _heat(left, noise, norm, cmap)
    _heat(right, ring, norm, cmap)
    left.set_yticks(range(len(methods)), methods, fontsize=10)
    right.set_yticks(range(len(methods)), [""] * len(methods))
    left.set_xticks(
        range(4),
        ["F34\nWhite", "N01\nAR(1)", "N02\nLaplace", "N03\nSparse"],
        fontsize=9,
    )
    right.set_xticks(
        range(5),
        [f"{c}\n{CONDITIONS[c].db} dB" for c in _RING],
        fontsize=9,
    )
    fig.text(
        0.02,
        0.96,
        "B   Noise and ringdown sensitivity",
        fontsize=18,
        weight="bold",
    )
    fig.text(0.23, 0.885, "Composite · noise type", fontsize=12, weight="bold")
    fig.text(
        0.62,
        0.885,
        "Ringdown · signal-to-noise ratio",
        fontsize=12,
        weight="bold",
    )
    cax = fig.add_axes((0.40, 0.075, 0.45, 0.018))
    fig.colorbar(
        image,
        cax=cax,
        orientation="horizontal",
        label="Post-event RMSE (mHz, log scale)",
    )
    _legend(fig, 0.035)
    _save(fig, folder, "noise", "Noise and ringdown sensitivity")


def _timing_counts(
    rows: list[dict[str, str]],
    methods: list[str],
) -> dict[tuple[str, int], tuple[int, int] | None]:
    expected = {frozenset(pair) for pair in combinations(methods, 2)}
    groups: dict[tuple[str, int], list[dict[str, str]]] = {}
    for row in rows:
        try:
            fps = int(row["fps"])
        except (KeyError, ValueError):
            continue
        groups.setdefault((row["case"], fps), []).append(row)
    result: dict[tuple[str, int], tuple[int, int] | None] = {}
    for case in _CASES:
        for fps in (50, 100):
            group = groups.get((case, fps), [])
            pairs = {frozenset((r.get("a", ""), r.get("b", ""))) for r in group}
            valid = (
                len(expected) == 120
                and len(group) == 120
                and pairs == expected
                and all(
                    r.get("status") == "ok"
                    and r.get("reversal") in ("0", "1")
                    and r.get("margin10") in ("0", "1")
                    for r in group
                )
            )
            result[case, fps] = (
                (
                    sum(int(r["reversal"]) for r in group),
                    sum(int(r["margin10"]) for r in group),
                )
                if valid
                else None
            )
    return result


def _timing(folder: Path, methods: list[str], rows: list[dict[str, str]]) -> None:
    counts = _timing_counts(rows, methods)
    fig = Figure(figsize=(12, 15))
    ax = fig.add_axes((0.29, 0.09, 0.67, 0.83))
    y = np.arange(len(_CASES))
    colors = ("#24759b", "#ba6035")
    for fps, offset, color in zip((50, 100), (-0.2, 0.2), colors):
        for i, case in enumerate(_CASES):
            value = counts[case, fps]
            if value is None:
                ax.text(1, i + offset, "\u00d7", color=_INK, va="center", fontsize=8)
                continue
            reversal, margin = value
            ax.barh(i + offset, reversal, height=0.34, color=color, zorder=2)
            ax.plot(
                margin,
                i + offset,
                marker="|",
                markersize=7,
                markeredgewidth=1.8,
                color="white" if margin > 0 else _INK,
                zorder=3,
            )
            ax.annotate(
                str(reversal),
                (reversal, i + offset),
                xytext=(3, 0),
                textcoords="offset points",
                va="center",
                fontsize=7,
                color=color,
            )
    ax.set_yticks(y, [_case_label(c) for c in _CASES], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 130)
    ax.set_xticks(range(0, 121, 20))
    ax.set_xlabel("Method pairs with a reversal (out of 120)")
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color="#dce1e5", zorder=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.text(0.02, 0.97, "C   Report timing sensitivity", fontsize=19, weight="bold")
    fig.text(
        0.02,
        0.946,
        "Bars show reversals across report offsets. Vertical ticks show pairs "
        "with a reversal exceeding ±10 mHz.",
        fontsize=10,
    )
    fig.legend(
        handles=[
            Patch(color=colors[0], label="50 frames/s"),
            Patch(color=colors[1], label="100 frames/s"),
            mpl.lines.Line2D(
                [],
                [],
                color=_INK,
                marker="|",
                linestyle="none",
                markersize=10,
                label="±10 mHz margin",
            ),
            mpl.lines.Line2D(
                [],
                [],
                color=_INK,
                marker="x",
                linestyle="none",
                label="Withheld",
            ),
        ],
        loc="lower left",
        bbox_to_anchor=(0.02, 0.015),
        ncol=4,
        frameon=False,
    )
    _save(fig, folder, "timing", "Report timing sensitivity")


def render_figures(report: Path) -> None:
    """Render editable SVG and vector PDF figures from a report's CSV files."""
    report = Path(report)
    rows = _read(report / "cells.csv")
    methods = _methods(report, rows)
    cells: dict[tuple[str, str], float] = {}
    for row in rows:
        key = (row["case"], row["estimator"])
        if key in cells:
            raise ValueError(f"Duplicate cell {key}")
        eligible = _number(row.get("eligible"))
        cells[key] = _number(row.get("post")) if eligible == 60 else math.nan
    timing = _read(report / "timing.csv")
    folder = report / "figures"
    folder.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context(_STYLE):
        _atlas(folder, methods, cells)
        _noise(folder, methods, cells)
        _timing(folder, methods, timing)
