"""Render a paired frequency screen and a reduced line transient from verified CSVs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib as mpl
from matplotlib.figure import Figure
import pandas as pd

from openfreqbench.io.trace_store import file_hash, new_directory

INK = "#16334a"
TEAL = "#00756e"
ORANGE = "#aa481c"
BLUE = "#355db3"
METHODS = {
    "TFT": (TEAL, "-"),
    "DynamicPhasor": (ORANGE, "--"),
    "ZeroCrossing": (BLUE, ":"),
}


def verified(folder: Path, filename: str) -> pd.DataFrame:
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    path = folder / filename
    expected = (
        summary["reports_sha256"]
        if filename == "reports.csv"
        else summary["files"][filename]
    )
    if file_hash(path) != expected:
        raise ValueError(f"Changed evidence in {filename}")
    return pd.read_csv(path)


def panel(title: str, caption: str) -> Figure:
    fig = Figure(figsize=(10, 6.8), facecolor="white")
    fig.text(0.105, 0.935, title, fontsize=19, fontweight="bold", color=INK)
    fig.text(0.105, 0.882, caption, fontsize=11, color=INK)
    fig.subplots_adjust(left=0.11, right=0.962, bottom=0.105, top=0.763, hspace=0.34)
    for ax in fig.subplots(2, 1):
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["bottom", "left"]].set_color("#8b9fad")
        ax.grid(axis="y", color="#dce6ed", linewidth=0.8)
        ax.tick_params(colors=INK)
        ax.set_axisbelow(True)
    return fig


def measurement(folder: Path) -> Figure:
    frame = verified(folder, "reports.csv")
    frame = frame[
        (frame["class"] == "P") & (frame.nominal_hz == 60) & (frame["case"] == "rising")
    ]
    if set(frame.method) != set(METHODS):
        raise ValueError("Run the default 60 Hz class P screen first")
    fig = panel(
        "Tracking a rising frequency at 60 reports/s",
        "Class P   /   58 to 62 Hz   /   +1 Hz/s   /   Signed errors at output time",
    )
    freq, rate = fig.axes
    for ax, limit, units in [(freq, 10, "FE (mHz)"), (rate, 0.4, "RFE (Hz/s)")]:
        ax.axhspan(-limit, limit, color="#dcefe8", label="Limit band")
        ax.set_ylabel(units, color=INK)
        ax.set_xlim(0, 4)
    for name, (color, style) in METHODS.items():
        r = frame[frame.method == name]
        x = r.time_s - r.time_s.min()
        freq.plot(
            x,
            1000 * (r.estimate_hz - r.reference_hz),
            style,
            color=color,
            lw=1.5,
            label=name,
        )
        if r.estimate_hz_s.notna().any():
            rate.plot(x, r.estimate_hz_s - r.reference_hz_s, style, color=color, lw=1.5)
    freq.set_yticks([-60, -40, -20, -10, 0, 10])
    rate.set_yticks([-1.0, -0.4, 0.0, 0.4])
    freq.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.015), ncol=4, frameon=False)
    rate.set_xlabel("Time from first scored report (s)")
    rate.set_title("ZeroCrossing supplies no ROCOF", loc="left", fontsize=10, color=INK)
    return fig


def transient(folder: Path) -> Figure:
    phases = verified(folder, "voltages.csv")
    estimates = verified(folder, "estimates.csv")
    fig = panel(
        "A voltage sag with a fixed 60 Hz source",
        "IEEE 13-node line 650632   /   Phase A   /   Unbalanced resistive loads   /   ngspice",
    )
    volts, departure = fig.axes
    for ax in fig.axes:
        ax.axvspan(200, 300, color="#f9e9da")
        ax.set_xlim(150, 400)
    volts.plot(phases.time_s * 1000, phases.a_pu, color=INK, lw=1.6)
    volts.set_ylim(-1.1, 1.1)
    volts.set_ylabel("Voltage (pu)")
    for name, (color, style) in METHODS.items():
        departure.plot(
            1000 * estimates.time_s,
            estimates[name + "_hz"] - 60,
            style,
            color=color,
            lw=1.65,
            label=name,
        )
    departure.set_ylabel("Estimate minus source (Hz)")
    departure.set_ylim(-0.45, 0.35)
    departure.set_xlabel("Time (ms)")
    departure.set_title(
        "Departure from the source frequency",
        loc="left",
        fontsize=10,
        color=INK,
    )
    handles, labels = departure.get_legend_handles_labels()
    volts.legend(
        handles,
        labels,
        loc="lower left",
        bbox_to_anchor=(-0.01, 1.015),
        ncol=3,
        frameon=False,
    )
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("screen", "emt", "output"):
        parser.add_argument("--" + flag, required=True, type=Path)
    args = parser.parse_args()
    with (
        new_directory(args.output) as target,
        mpl.rc_context({"svg.fonttype": "none", "svg.hashsalt": "ofb-protocols-v1"}),
    ):
        for name, fig in [
            ("frequency-screen", measurement(args.screen)),
            ("line-emt", transient(args.emt)),
        ]:
            fig.savefig(target / f"{name}.svg", metadata={"Date": None})
            fig.savefig(target / f"{name}.png", dpi=150)
            fig.savefig(target / f"{name}.pdf", metadata={"CreationDate": None})
            fig.savefig(target / f"{name}-preview.png", dpi=80)


if __name__ == "__main__":
    main()
