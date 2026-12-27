"""Effect of nominal_hz=50 on 50 Hz records, protocol nominal340-v1 (#340).

``run`` makes the registered run, ``tables`` prints the tables of the note from
the saved cells, and ``check`` repeats the first blocks against the saved ones.
"""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
import hashlib
from itertools import product
import json
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
import pandas as pd
from threadpoolctl import threadpool_limits

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.scenarios.registry import ScenarioRegistry

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs/next/protocols/nominal340.json"
PROTOCOL_SHA256 = "3640a0f5bafa8b092e5b5700eeef29ea921fefce0597cb4bc527dbd9d7ebc68c"
OUTPUT = ROOT / "docs/next/evidencia/nominal340"
EXCLUDED = {
    "EKF_Freq",
    "RAEKF",
    "UKF",
    "CKF",
    "Adaptive_EKF",
    "LKF",
    "Baseline_Passthrough",
    "PI_GRU",
}
NOMINAL = 50.0
DEFAULT = 60.0
TIE_HZ = 1e-6
NEEDED = 15
KEY = ["condition", "method", "window"]
Array = NDArray[np.float64]
Mask = NDArray[np.bool_]
Trace = tuple[Array, Mask]
Row = dict[str, Any]


def protocol() -> Row:
    text = PROTOCOL.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest() != PROTOCOL_SHA256:
        raise ValueError("Protocol nominal340-v1 changed")
    return dict(json.loads(text))


def methods() -> list[str]:
    return [name for name in EstimatorRegistry.list_names() if name not in EXCLUDED]


def record(p: Row, condition: str, block: int, split: int) -> tuple[Array, Array]:
    """Voltage and true frequency of one registered record."""
    case = p["input"]["conditions"][condition]
    rng = np.random.default_rng([split, block])
    phase, shift = float(rng.uniform(0, 2 * np.pi)), float(rng.uniform(-1, 1))
    frequency = {key: value + shift for key, value in case["frequency"].items()}
    params = {
        **case["params"],
        **frequency,
        "fs_hz": float(p["input"]["fs_hz"]),
        "T_s": p["input"]["duration_s"],
        "phi0_rad": phase,
        "seed": split * 100 + block,
    }
    built = ScenarioRegistry.build(case["scenario"], params).build()
    voltage = np.asarray(built.v[:, 0], dtype=float)
    return voltage + case.get("added_offset_pu", 0.0), np.asarray(built.f_true)


def stream(p: Row, name: str, voltage: Array, arm: str) -> Trace:
    """Counted samples of ``update()`` in one arm."""
    fs = float(p["input"]["fs_hz"])
    config: Row = {"fs": fs} if arm == "omitted" else {"fs": fs, "nominal_hz": NOMINAL}
    estimator: Any = EstimatorRegistry.build(name, config=config)
    if arm == "window60":  # cause arm: only the averaging window of the default
        estimator._win = round(fs / DEFAULT)
        for buffer in ("_d_n_buf", "_q_n_buf"):
            zeros = deque([0.0] * estimator._win, maxlen=estimator._win)
            setattr(estimator, buffer, zeros)
    values, valid = np.empty(len(voltage)), np.empty(len(voltage), dtype=bool)
    for i, sample in enumerate(voltage.tolist()):
        out = estimator.update(sample, i / fs)
        values[i], valid[i] = out.frequency_hz, out.valid
    return values, valid & np.isfinite(values)


def score(
    p: Row,
    truth: Array,
    first: Trace,
    second: Trace,
    nominals: tuple[float, float] = (DEFAULT, NOMINAL),
) -> list[Row]:
    """One row per window: ``first`` is omitted and ``second`` is given."""
    fs, rows = p["input"]["fs_hz"], []
    for window, (start, stop) in p["windows_s"].items():
        part = slice(round(start * fs), round(stop * fs))
        a, b = first[0][part], second[0][part]
        seen_a, seen_b = first[1][part], second[1][part]
        both = seen_a & seen_b
        row: Row = {
            "window": window,
            "coverage_omitted": float(seen_a.mean()),
            "coverage_given": float(seen_b.mean()),
            "identical": bool(
                np.array_equal(seen_a, seen_b) and np.array_equal(a[both], b[both]),
            ),
            "echo_omitted": (
                float(np.mean(a[seen_a] == nominals[0])) if seen_a.any() else np.nan
            ),
            "echo_given": (
                float(np.mean(b[seen_b] == nominals[1])) if seen_b.any() else np.nan
            ),
        }
        for label, values in (("omitted", a), ("given", b)):
            error = values[both] - truth[part][both]
            row[f"rmse_{label}"] = (
                float(np.sqrt(np.mean(error**2))) if both.any() else np.nan
            )
            row[f"peak_{label}"] = float(np.abs(error).max()) if both.any() else np.nan
        rows.append(row)
    return rows


def work(task: tuple[str, int, int, tuple[str, ...]]) -> list[Row]:
    condition, block, split, names = task
    p = protocol()
    voltage, truth = record(p, condition, block, split)
    rows = []
    with threadpool_limits(limits=1):
        for name in names:
            omitted = stream(p, name, voltage, "omitted")
            given = stream(p, name, voltage, "given")
            base = {"condition": condition, "block": block, "method": name}
            rows += [base | row for row in score(p, truth, omitted, given)]
            if name == "DDSRF_PLL" and condition == "tone":
                changed = stream(p, name, voltage, "window60")
                base = base | {"method": "DDSRF_PLL window60"}
                rows += [base | row for row in score(p, truth, omitted, changed)]
    return rows


def trials(
    blocks: Iterable[int],
    workers: int,
    split: int = 340200,
    names: list[str] | None = None,
) -> pd.DataFrame:
    chosen = tuple(names or methods())
    tasks = [
        (condition, block, split, chosen)
        for condition, block in product(protocol()["input"]["conditions"], blocks)
    ]
    with ProcessPoolExecutor(workers) as pool:
        rows = [row for part in pool.map(work, tasks) for row in part]
    return pd.DataFrame(rows).sort_values([*KEY, "block"], ignore_index=True)


def label(group: pd.DataFrame) -> str:
    """Registered label of one cell."""
    if group.identical.all():
        return "identical"
    change = group.rmse_given - group.rmse_omitted
    if change.isna().any():
        return "withheld"
    if (change < -TIE_HZ).sum() >= NEEDED:
        return "helps"
    if (change > TIE_HZ).sum() >= NEEDED:
        return "hurts"
    return "undecided"


def summarize(table: pd.DataFrame) -> pd.DataFrame:
    """Mean, median and maximum of every cell. No cell is dropped."""
    rows = []
    for key, group in table.groupby(KEY, sort=True):
        change = group.rmse_given - group.rmse_omitted
        row: Row = dict(zip(KEY, key, strict=True)) | {
            "label": label(group),
            "blocks": len(group),
            "scored": int(change.notna().sum()),
        }
        for name, values in (
            ("omitted", group.rmse_omitted),
            ("given", group.rmse_given),
            ("change", change),
        ):
            for statistic in ("mean", "median", "max"):
                row[f"{name}_{statistic}"] = getattr(values, statistic)()
        row["change_min"] = change.min()
        for name in ("peak_omitted", "peak_given"):
            row[name] = group[name].max()
        for name in ("coverage", "echo"):
            for arm in ("omitted", "given"):
                row[f"{name}_{arm}"] = group[f"{name}_{arm}"].mean()
        rows.append(row)
    return pd.DataFrame(rows)


def markdown(header: list[str], rows: Iterable[Iterable[Any]]) -> str:
    lines = [header, ["---"] * len(header), *([str(x) for x in row] for row in rows)]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def mhz(value: float) -> str:
    return "—" if np.isnan(value) else f"{1000 * value:.3g}"


def tables(cells: pd.DataFrame) -> str:
    """Label counts and, for every cell that changes, its sizes in mHz."""
    order = ["helps", "hurts", "undecided", "identical", "withheld"]
    registered = cells[~cells.method.str.contains(" ")]  # without the cause arm
    counts = registered.pivot_table(
        index=["condition", "window"],
        columns="label",
        values="method",
        aggfunc="count",
        fill_value=0,
        sort=False,
    ).reindex(columns=order, fill_value=0)
    parts = [
        "## Methods per label\n",
        markdown(
            ["condition", "window", *order],
            [[*index, *row] for index, row in zip(counts.index, counts.to_numpy())],
        ),
    ]
    changed = cells[~cells.label.isin(["identical"])]
    for condition, group in changed.groupby("condition"):
        parts += [
            f"\n## {condition}: RMSE omitted / given and change, mHz\n",
            markdown(
                [
                    "method",
                    "window",
                    "label",
                    "mean",
                    "median",
                    "max",
                    "change mean",
                    "change median",
                    "change max",
                    "echo",
                ],
                (
                    [
                        f"`{r.method}`",
                        r.window,
                        r.label,
                        f"{mhz(r.omitted_mean)} / {mhz(r.given_mean)}",
                        f"{mhz(r.omitted_median)} / {mhz(r.given_median)}",
                        f"{mhz(r.omitted_max)} / {mhz(r.given_max)}",
                        mhz(r.change_mean),
                        mhz(r.change_median),
                        mhz(r.change_max),
                        f"{r.echo_omitted:.2f} / {r.echo_given:.2f}",
                    ]
                    for r in group.itertuples()
                ),
            ),
        ]
    return "\n".join(parts) + "\n"


def save(table: pd.DataFrame, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    options: Row = {"index": False, "float_format": "%.9g", "lineterminator": "\n"}
    table.to_csv(
        output / "blocks.csv.gz",
        compression={"method": "gzip", "mtime": 0},
        **options,
    )
    cells = summarize(table)
    cells.to_csv(output / "cells.csv", **options)
    (output / "tables.md").write_text(
        "# Tables of nominal340-v1\n\n" + tables(cells),
        encoding="utf8",
        newline="\n",
    )


def check(workers: int, blocks: int = 2) -> None:
    """Repeat the first blocks, and rebuild the cells from the saved blocks."""
    saved = pd.read_csv(OUTPUT / "blocks.csv.gz")
    again = trials(range(blocks), workers)
    expected = saved[saved.block < blocks].reset_index(drop=True)
    pd.testing.assert_frame_equal(again, expected, rtol=1e-6, atol=1e-9)
    cells = pd.read_csv(OUTPUT / "cells.csv", keep_default_na=True)
    # The blocks keep nine digits, so a difference of 10 Hz values rounds near 1e-8.
    pd.testing.assert_frame_equal(summarize(saved), cells, rtol=1e-6, atol=1e-7)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "tables", "check"))
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.action == "run":
        if (args.output / "blocks.csv.gz").exists():
            raise SystemExit("The registered run already exists")
        save(trials(range(protocol()["input"]["blocks"]), args.workers), args.output)
    elif args.action == "tables":
        print(tables(pd.read_csv(OUTPUT / "cells.csv")))
    else:
        check(args.workers)
        print("The saved blocks and cells were reproduced")


if __name__ == "__main__":
    main()
