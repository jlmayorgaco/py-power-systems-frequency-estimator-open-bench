"""Reproduce the registered tracking-271-v1 negative control experiment offline."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.io.trace_store import file_hash, new_directory, write_json

PROTOCOL = Path(__file__).resolve().parents[1] / "docs/next/protocols/tracking271.json"
SPEC = json.loads(PROTOCOL.read_text(encoding="utf8"))
FS = SPEC["sample_rate_hz"]
N = SPEC["samples"]
METHODS = ("crossing", "nominal", "frozen")
WINDOWS = {"onset": (0, 200), "late": (1500, 5000)}
Row = dict[str, Any]


def signal(seed: int, nominal: int, case: str):
    """Generate paired observations with an analytically integrated phase."""
    if nominal not in SPEC["nominal_hz"] or case not in SPEC["cases"]:
        raise ValueError("Outside the registered tracking protocol")
    rng = np.random.Generator(np.random.PCG64(seed))
    onset = int(rng.integers(2500, 3501))
    phase = rng.uniform(-np.pi, np.pi)
    sign = -1 if case.endswith("minus") else 1
    offset = sign * rng.uniform(0.35, 0.90) * case.startswith("offset")
    slope = sign * rng.uniform(1, 4) * case.startswith("ramp")
    step = sign * rng.uniform(0.4, 1.2) * case.startswith("step")
    samples = np.arange(N)
    t = samples / FS
    elapsed = np.maximum(samples - onset, 0) / FS
    cycles = (nominal + offset) * t + slope * elapsed**2 / 2 + step * elapsed
    voltage = np.cos(phase + 2 * np.pi * cycles)
    if case == "fixed_sag":
        voltage[onset:] *= 0.75
    voltage += 0.002 * rng.standard_normal(N)
    reference = nominal + offset + slope * elapsed + step * (samples >= onset)
    return t, voltage, reference, onset


def crossing(t: np.ndarray, voltage: np.ndarray):
    """Emit at detection, retain the interval midpoint. A rising event includes exact zero."""
    if (
        t.ndim != 1
        or t.shape != voltage.shape
        or not np.isfinite([t, voltage]).all()
        or np.any(np.diff(t) <= 0)
    ):
        raise ValueError("Expected finite observations and increasing timestamps")
    outputs = np.full((3, len(t)), np.nan)
    armed = False
    prior = None
    for i, v in enumerate(voltage):
        if i:
            outputs[:, i] = outputs[:, i - 1]
        if v < -0.25:
            armed = True
        if i and armed and voltage[i - 1] < 0 <= v:
            root = t[i - 1] - voltage[i - 1] * (t[i] - t[i - 1]) / (v - voltage[i - 1])
            if prior is not None:
                outputs[:, i] = (1 / (root - prior), (root + prior) / 2, t[i])
            prior = root
            armed = False
    return tuple(outputs)


def _streak(x: np.ndarray, y: np.ndarray) -> float | None:
    # Compare in Hz to preserve the inclusive decimal endpoint at 50 and 60 Hz.
    ok = (x >= y - 0.1) & (x <= y + 0.1) & np.isfinite(x) & np.isfinite(y)
    cumulative = np.r_[0, np.cumsum(ok)]
    start = np.flatnonzero(cumulative[200:] - cumulative[:-200] == 200)
    return float(start[0] * 1000 / FS) if len(start) else None


def trial(seed: int, nominal: int, case: str) -> list[Row]:
    t, v, reference, event = signal(seed, nominal, case)
    y, stamp, emitted = crossing(t, v)
    first = np.flatnonzero(np.isfinite(y))
    estimates = np.vstack([y, np.full(N, nominal), np.full(N, y[event - 1])])
    times = (stamp, None, np.full(N, stamp[event - 1]))
    rows = []
    for window, (a, b) in WINDOWS.items():
        span = slice(event + a, event + b)
        shared = np.isfinite(estimates[:, span]).all(axis=0) & np.isfinite(
            reference[span],
        )
        count = int(shared.sum())
        eligible = count >= 0.95 * (b - a)
        for i, name in enumerate(METHODS):
            err = (estimates[i, span] - reference[span])[shared]
            physical = times[i]
            age = (
                None
                if physical is None or not count
                else float(np.mean((t[span] - physical[span])[shared]) * 1000)
            )
            rows.append(
                dict(
                    seed=seed,
                    nominal_hz=nominal,
                    case=case,
                    event_sample=event,
                    window=window,
                    method=name,
                    expected=b - a,
                    common=count,
                    valid=int(np.isfinite(estimates[i, span]).sum()),
                    eligible=eligible,
                    rmse_mhz=(
                        float(1000 * np.sqrt(np.mean(err**2))) if eligible else None
                    ),
                    age_ms=age,
                    acquisition_ms=(
                        float(1000 * emitted[first[0]])
                        if i == 0 and first.size
                        else None
                    ),
                    settling_start_ms=_streak(
                        estimates[i, event : event + 5000],
                        reference[event : event + 5000],
                    ),
                ),
            )
    return rows


def summarize(rows: list[Row], split: str) -> Row:
    """Average the twelve dynamic cells within a block before bootstrapping."""
    part = SPEC[split]
    seeds = range(part["first_seed"], part["first_seed"] + part["blocks"])
    lookup = {
        (r["seed"], r["nominal_hz"], r["case"], r["window"], r["method"]): r
        for r in rows
    }
    if len(lookup) != len(rows):
        raise ValueError("Duplicate observation")
    # All methods share the same support, including the frozen comparator.
    # If any member is unavailable, withhold the entire trial-window.
    qualified = set()
    for seed in seeds:
        for f in SPEC["nominal_hz"]:
            for case in SPEC["cases"]:
                for w, (start, stop) in WINDOWS.items():
                    triplet = [lookup[seed, f, case, w, m] for m in METHODS]
                    if len({r["common"] for r in triplet}) == 1 and all(
                        r["eligible"]
                        and r["expected"] == stop - start
                        and 0.95 * r["expected"]
                        <= r["common"]
                        <= r["valid"]
                        <= r["expected"]
                        and r["rmse_mhz"] is not None
                        and np.isfinite(r["rmse_mhz"])
                        and r["rmse_mhz"] >= 0
                        for r in triplet
                    ):
                        qualified.add((seed, f, case, w))
    blocks = []
    cells = []
    for w in WINDOWS:
        for f in SPEC["nominal_hz"]:
            for case in SPEC["cases"]:
                for method in METHODS:
                    group = [lookup[s, f, case, w, method] for s in seeds]

                    def mean(key: str, group: list[Row] = group) -> float | None:
                        keep = [r[key] for r in group if r[key] is not None]
                        return float(np.mean(keep)) if keep else None

                    valid_count = sum((s, f, case, w) in qualified for s in seeds)
                    cells.append(
                        dict(
                            nominal_hz=f,
                            case=case,
                            window=w,
                            method=method,
                            planned=len(seeds),
                            eligible=valid_count,
                            rmse_mhz=(
                                mean("rmse_mhz") if valid_count == len(seeds) else None
                            ),
                            age_ms=mean("age_ms"),
                            age_observed=sum(r["age_ms"] is not None for r in group),
                            acquisition_ms=mean("acquisition_ms"),
                            acquisition_observed=sum(
                                r["acquisition_ms"] is not None for r in group
                            ),
                            settled=sum(
                                r["settling_start_ms"] is not None for r in group
                            ),
                            settling_start_ms=mean("settling_start_ms"),
                        ),
                    )
    if len(rows) != len(cells) * len(seeds):
        raise ValueError("Unexpected tracking trial")
    for seed in seeds:
        differences = []
        for f in SPEC["nominal_hz"]:
            for case in SPEC["cases"][1:]:
                a, b = (
                    lookup[seed, f, case, "late", m]["rmse_mhz"] for m in METHODS[:2]
                )
                if (seed, f, case, "late") in qualified:
                    differences.append(a - b)
        if len(differences) == 12:
            blocks.append(float(np.mean(differences)))
    complete = len(blocks) == len(seeds)
    primary = dict(
        planned=len(seeds),
        eligible=len(blocks),
        delta_mhz=float(np.mean(blocks)) if complete else None,
        ci95_mhz=None,
    )
    if complete and split == "confirmation":
        rng = np.random.Generator(np.random.PCG64(271995))
        draws = rng.choice(blocks, size=(10000, len(blocks)), replace=True).mean(axis=1)
        primary["ci95_mhz"] = np.percentile(draws, [2.5, 97.5]).tolist()
    return dict(
        id=SPEC["id"],
        protocol_sha256=file_hash(PROTOCOL),
        split=split,
        primary=primary,
        cells=cells,
    )


def render(summary: Row, folder: Path) -> None:
    """Separate time windows so the steady error cannot hide onset behavior."""
    import matplotlib as mpl
    from matplotlib.figure import Figure

    cells = summary["cells"]
    right_limit = max(1400.0, 1.1 * max(row["rmse_mhz"] or 0.0 for row in cells))
    labels = [c.replace("_", " ") for c in SPEC["cases"]]
    with mpl.rc_context({"svg.hashsalt": "ofb271", "svg.fonttype": "none"}):
        fig = Figure(figsize=(12, 8), layout="constrained")
        axes = fig.subplots(2, 2, sharey=True)
        for ax, (window, nominal) in zip(
            axes.flat,
            [(w, f) for f in SPEC["nominal_hz"] for w in WINDOWS],
            strict=True,
        ):
            for idx, (key, color, symbol, label) in enumerate(
                zip(
                    METHODS,
                    ("#0A635A", "#BA451F", "#314F88"),
                    ("o", "x", "^"),
                    ("Rising crossings", "Nominal", "Frozen"),
                    strict=True,
                ),
            ):
                group = [
                    r
                    for r in cells
                    if r["window"] == window
                    and r["nominal_hz"] == nominal
                    and r["method"] == key
                ]
                values = [
                    r["rmse_mhz"] if r["rmse_mhz"] is not None else np.nan
                    for r in group
                ]
                ax.scatter(
                    values,
                    np.arange(len(group)) + (idx - 1) * 0.2,
                    color=color,
                    label=label,
                    marker=symbol,
                    s=35,
                )
            ax.set_yticks(range(len(labels)), labels)
            ax.set_ylim(len(labels) - 0.45, -0.55)
            ax.set_xscale("symlog", linthresh=10)
            ax.set_xlim(-0.8, right_limit)
            ax.set_xticks(
                [0, 5, 10, 30, 100, 300, 1000],
                ["0", "5", "10", "30", "100", "300", "1000"],
            )
            ax.grid(axis="x", alpha=0.22)
            ax.spines[["top", "right"]].set_visible(False)
            ax.set_xlabel("Mean trial RMSE (mHz) · log scale above 10")
            left, right = WINDOWS[window]
            ax.set_title(
                f"{nominal} Hz   /   {left/10:g} to {right/10:g} ms",
                loc="left",
            )
        fig.suptitle(
            "Tracking and disturbance rejection   ·   "
            + summary["split"]
            + "   ·   "
            + str(summary["primary"]["planned"])
            + " paired blocks",
            fontsize=14,
        )
        handles, names = axes[0, 0].get_legend_handles_labels()
        fig.legend(
            handles,
            names,
            loc="outside lower center",
            ncols=3,
            frameon=False,
        )
        for ext in ("pdf", "svg"):
            metadata = {"Date": None} if ext == "svg" else {"CreationDate": None}
            fig.savefig(folder / f"tracking.{ext}", metadata=metadata)


def run(split: str, destination: Path) -> Row:
    part = SPEC[split]
    with new_directory(destination) as stage:
        rows = [
            row
            for seed in range(part["first_seed"], part["first_seed"] + part["blocks"])
            for nominal in SPEC["nominal_hz"]
            for case in SPEC["cases"]
            for row in trial(seed, nominal, case)
        ]
        summary = summarize(rows, split)
        for name, table in (("trials", rows), ("cells", summary["cells"])):
            with (stage / f"{name}.csv").open(
                "w",
                encoding="utf8",
                newline="",
            ) as stream:
                writer = csv.DictWriter(stream, list(table[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(table)
        write_json(stage / "summary.json", summary)
        render(summary, stage)
        write_json(
            stage / "manifest.json",
            {p.name: file_hash(p) for p in sorted(stage.iterdir())},
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--split",
        choices=("calibration", "confirmation"),
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.split, args.output)["primary"]))
