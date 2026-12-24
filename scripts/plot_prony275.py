"""Render the paired scheduling and solver checks from compact #275 evidence."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib as mpl
from matplotlib.figure import Figure
import numpy as np

INK = "#112e50"
MUTED = "#496177"
TEAL = "#007996"
RUST = "#ab4626"
GRID = "#dbe4eb"


def load(folder):
    pairs = json.loads((folder / "paired.json").read_bytes())
    solvers = json.loads((folder / "solver.json").read_bytes())
    if pairs["baseline_sha256"] != solvers["verified_inventory_sha256"]:
        raise ValueError("Different benchmark references")
    a, b = [], []
    if [pair["block"] for pair in pairs["pairs"]] != list(range(6)):
        raise ValueError("Expected the six fixed scheduling pairs")
    for pair in pairs["pairs"]:
        trials = pair["trials"]
        first = bool(pair["block"] % 2)
        if [r["grouped"] for r in trials] != [first, not first]:
            raise ValueError("Expected alternating orders")
        by_arm = {r["grouped"]: r["elapsed_s"] for r in trials}
        a.append(by_arm[False])
        b.append(by_arm[True])
    vals = np.array([a, b])
    if not np.isfinite(vals).all() or np.any(vals <= 0):
        raise ValueError("Invalid trial times")
    counts = []
    for case in ("N03-14", "N03-47"):
        result = solvers["cases"][case]["full_trace_equivalence_blas_1"][
            "to_verified_209_prony"
        ]
        counts.append(
            [
                result[method]["outside_tolerance"]
                for method in ("svd", "scipy-svd", "gram-eigh")
            ],
        )
    return vals, np.array(counts)


def draw(values, counts):
    fig = Figure(figsize=(11.4, 5.0), facecolor="white")
    fig.text(
        0.05,
        0.915,
        "OpenFreqBench    /    PRONY     +     275",
        color=TEAL,
        weight="bold",
        size=10,
    )
    fig.text(
        0.05,
        0.823,
        "Reutilización del historial y estabilidad del cálculo",
        color=INK,
        weight="bold",
        size=19,
    )
    left, right = fig.add_axes((0.105, 0.195, 0.345, 0.425)), fig.add_axes(
        (0.66, 0.195, 0.275, 0.425),
    )
    for x, title, sub in (
        (
            0.05,
            "A    Tiempo por bloque",
            "F25, F26 y F27 · Prony compilado · un proceso",
        ),
        (
            0.535,
            "B    Muestras fuera de tolerancia",
            "Ruido impulsivo · traza completa · un hilo BLAS",
        ),
    ):
        fig.text(x, 0.717, title, size=12.5, weight="bold", color=INK)
        fig.text(x, 0.67, sub, size=9.4, color=MUTED)
    for axis in (left, right):
        axis.set_axisbelow(True)
        axis.tick_params(length=0, labelsize=9, pad=6, labelcolor=INK)
        for spine in axis.spines.values():
            spine.set_visible(False)
    left.grid(axis="y", color=GRID, lw=0.8)
    blocks = np.arange(values.shape[1])
    left.vlines(blocks, values[0], values[1], color="#91a8b8", lw=2)
    for y, label, color, marker in zip(
        values,
        ("Orden original", "Prefijos agrupados"),
        (INK, TEAL),
        ("o", "D"),
        strict=True,
    ):
        left.scatter(blocks, y, s=38, color=color, marker=marker, label=label, zorder=3)
    left.set_xticks(blocks, [f"{b:02}" for b in blocks])
    left.set_xlim(-0.45, len(blocks) - 0.55)
    left.set_ylim(0, values.max() * 1.13)
    left.set_ylabel("Tiempo de pared (s)", color=INK, size=10)
    left.set_xlabel("Bloque pareado", color=INK, size=10)
    right.grid(axis="x", color=GRID, lw=0.8)
    positions = np.arange(3)
    for index, (label, color) in enumerate((("N03-14", INK), ("N03-47", RUST))):
        bars = right.barh(
            positions + (0.16 if index else -0.16),
            counts[index],
            height=0.255,
            color=color,
            label=label,
        )
        right.bar_label(bars, fontsize=9, color=color, padding=4)
    right.set_yticks(positions, ["SVD NumPy", "SVD SciPy", "Gram"])
    right.invert_yaxis()
    right.set_xlim(0, max(1, counts.max() * 1.22))
    right.set_xlabel("Muestras frente a la referencia P03", color=INK, size=10)
    for axis in (left, right):
        axis.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.255),
            fontsize=9,
            ncol=2,
            frameon=False,
            handlelength=1.3,
            columnspacing=1.5,
        )
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with mpl.rc_context({"svg.hashsalt": "prony-275", "font.family": "DejaVu Sans"}):
        fig = draw(*load(args.evidence))
        fig.savefig(
            args.output,
            dpi=170,
            metadata={"Date": None} if args.output.suffix == ".svg" else {},
        )


if __name__ == "__main__":
    main()
