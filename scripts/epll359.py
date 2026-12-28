"""Post-hoc paired EPLL diagnostics. Run python -m scripts.epll359 --workers 3."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scripts import nominal340 as baseline
from scripts.nominal340_posthoc import FS, PHASES, STARTS_HZ, TONE_HZ

from openfreqbench.estimators.monophasic.f0_pll.epll import EPLLEstimator

OUTPUT = baseline.ROOT / "docs/next/evidencia/epll359"
KEYS = ["case", "start_hz", "window"]
ARMS = ("legacy", "scaled")


def record(case: str, block: int) -> tuple[np.ndarray, np.ndarray]:
    if case in ("clean", "low_far"):
        phase = 2 * np.pi * block / PHASES
        v = np.sin(2 * np.pi * TONE_HZ * np.arange(3 * FS) / FS + phase)
        if case == "low_far":
            v *= 0.8
        return v, np.full(v.size, TONE_HZ)
    if case == "sag":
        v = np.sin(2 * np.pi * 60 * np.arange(3 * FS) / FS)
        v[FS:] *= 0.5
        return v, np.full(v.size, 60.0)
    return baseline.record(baseline.protocol(), case, block, 340200)


def pair(task: tuple[str, float, int]) -> list[dict[str, Any]]:
    case, start, block = task
    v, truth = record(case, block)
    windows = {"late": slice(-2000, None)}
    if case == "clean":
        windows["early"] = slice(8000, 10000)
    rows = {
        name: {"case": case, "start_hz": start, "block": block, "window": name}
        for name in windows
    }
    for arm in ARMS:
        config: dict[str, Any] = {"fs": float(FS), "nominal_hz": start}
        if arm == "scaled":
            config["capture_policy"] = "scaled-amplitude-v1"
        model = EPLLEstimator(config=config)
        frequency, amplitude = np.empty_like(v), np.empty_like(v)
        valid = np.empty(len(v), dtype=bool)
        for i, sample in enumerate(v.tolist()):
            out = model.update(sample, i / FS)
            frequency[i], amplitude[i], valid[i] = (
                out.frequency_hz,
                out.amplitude_pu,
                out.valid,
            )
        for name, sl in windows.items():
            error = frequency[sl] - truth[sl]
            if (
                len(error) != 2000
                or not valid[sl].all()
                or not np.isfinite(error).all()
            ):
                raise ValueError(f"Missing paired support in {task} {arm} {name}")
            rows[name][arm] = float(np.sqrt(np.mean(error**2)))
            if case == "sag":
                rows[name][arm + "_amp_rmse_pu"] = float(
                    np.sqrt(np.mean((amplitude[sl] - 0.5) ** 2)),
                )
    return list(rows.values())


def summarize(table: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for key, group in table.groupby(KEYS, sort=True):
        row = dict(zip(KEYS, key, strict=True))
        row["pairs"] = len(group)
        for arm in ARMS:
            values = group[arm]
            for stat in ("mean", "median", "max"):
                row[f"{arm}_{stat}"] = values.agg(stat)
            row[f"{arm}_over_10_hz"] = (values > 10).sum()
        delta = group.scaled - group.legacy
        row["worse"] = (delta > 1e-6).sum()
        row["max_delta_hz"] = delta.max()
        rows.append(row)
    return pd.DataFrame(rows)


def ablation() -> pd.DataFrame:
    """Change only the frequency floor or amplitude update on known failures."""
    rows = []
    for start, block in ((45.0, 0), (50.0, 6), (60.0, 9)):
        v, _ = record("clean", block)
        for gain, floor in product((0.5, 0.0, 0.5 / FS), (40.0, 0.0)):
            model = EPLLEstimator(config={"fs": FS, "nominal_hz": start, "mu_A": gain})
            # Local diagnostic only. Never relax an actual benchmark validity band.
            model.MIN_VALID_FREQ_HZ = floor
            f = np.array(
                [model.update(x, i / FS).frequency_hz for i, x in enumerate(v)],
            )
            rows.append(
                {
                    "start_hz": start,
                    "phase_deg": block * 30,
                    "amplitude_step": gain,
                    "floor_hz": floor,
                    "first_half_second_min_hz": f[: FS // 2].min(),
                    "at_half_second_hz": f[FS // 2 - 1],
                    "late_mean_hz": f[-2000:].mean(),
                    "late_rmse_hz": np.sqrt(np.mean((f[-2000:] - TONE_HZ) ** 2)),
                },
            )
    return pd.DataFrame(rows)


def plot_capture(table: pd.DataFrame, path: Path) -> None:
    """Display every clean phase and the cost of a far start in the early window."""
    import matplotlib as mpl
    from matplotlib.backends.backend_svg import FigureCanvasSVG
    from matplotlib.figure import Figure

    fig = Figure(figsize=(10, 5.1))
    FigureCanvasSVG(fig)
    axes = fig.subplots(1, 2, sharey=True)
    for ax, window, label in zip(axes, ("early", "late"), ("0.8-1.0 s", "2.8-3.0 s")):
        subset = table[(table["case"] == "clean") & (table.window == window)]
        for arm, color, marker, shift in (
            ("legacy", "#a33e18", "o", -0.55),
            ("scaled", "#006883", "x", 0.55),
        ):
            x = subset.start_hz + shift + (subset.block - 5.5) * 0.055
            ax.scatter(
                x,
                subset[arm],
                color=color,
                marker=marker,
                s=17,
                lw=1.0,
                alpha=0.8,
                label=arm.capitalize(),
            )
        ax.axhline(10, color="#5f727c", linestyle="--", linewidth=0.9)
        ax.set_title(label, loc="left", fontsize=12, weight="bold")
        ax.set_xticks(STARTS_HZ)
        ax.set_xlabel("Starting frequency (Hz)")
        ax.set_yscale("log")
        ax.set_ylim(1e-11, 100)
        ax.set_yticks([1e-10, 1e-8, 1e-6, 1e-4, 1e-2, 1, 10])
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=0.22)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Frequency RMSE (Hz, log scale)")
    fig.suptitle(
        "EPLL acquisition on a clean 50.5 Hz tone",
        x=0.105,
        ha="left",
        weight="bold",
    )
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc="upper right",
        ncol=2,
        frameon=False,
    )
    fig.subplots_adjust(top=0.82, left=0.105, right=0.98, bottom=0.2, wspace=0.13)
    fig.text(
        0.105,
        0.045,
        "12 phases per start and policy, offset for visibility. Dashed line at 10 Hz. "
        "All 2,000 samples per window were valid.",
        fontsize=9,
    )
    with mpl.rc_context({"svg.hashsalt": "ofb-epll359", "svg.fonttype": "none"}):
        fig.savefig(path, metadata={"Date": None})
    lines = path.read_text(encoding="utf8").splitlines()
    path.write_text(
        "".join(line.rstrip() + "\n" for line in lines),
        encoding="utf8",
        newline="\n",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    p = baseline.protocol()["input"]
    tasks = [
        *product(["clean"], STARTS_HZ, range(PHASES)),
        *product(p["conditions"], [50.0, 60.0], range(p["blocks"])),
        ("sag", 60.0, 0),
        ("low_far", 70.0, 0),
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = [row for part in pool.map(pair, tasks) for row in part]
    table = pd.DataFrame(rows)
    summary = summarize(table)
    args.output.mkdir(parents=True, exist_ok=True)
    for stem, frame in (
        ("pairs", table),
        ("summary", summary),
        ("ablation", ablation()),
    ):
        frame.to_csv(
            args.output / f"{stem}.csv",
            index=False,
            float_format="%.10g",
            lineterminator="\n",
        )
    plot_capture(table, args.output / "capture.svg")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
