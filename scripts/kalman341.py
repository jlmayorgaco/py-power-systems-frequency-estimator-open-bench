"""Scaled frequency floor and RMS start of the two-state Kalman filters (#341)."""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import hashlib
import itertools
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
from typing import Any, NamedTuple

import numpy as np
from scripts import capture279 as base279
from scripts.frozen_source import export_tree
from scripts.kalman212 import rms_amplitude

from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = base279.ROOT
PROTOCOL = ROOT / "docs/next/protocols/kalman341.json"
LOCK = "77422fe971851d6fce9bf69e7af0f79382531d9a34bc8185cba6a3cab7f70022"
EVIDENCE = ROOT / "docs/next/evidencia/kalman341"
BASELINE = "91e2018f2e57dc62d5c6fbf7b7869e1d3dad9d9f"

FS, N, STRATA = base279.FS, base279.N, base279.STRATA
CONFIRMATION, DEVELOPMENT, STRESS = 341_200, 341_100, 341_300
BLOCKS, FEW_BLOCKS = 60, 10
BOOTSTRAP_SEED = 3_412_026
NOMINALS = (50, 60)
STARTS = {"below": -10.0, "nominal": 0.0, "above": 10.0}
CONDITIONS = ("snr20", "dc", "harmonic", "sag", "onset", "low")
FILTERS = ("UKF", "CKF", "EKF_Freq", "Adaptive_EKF", "RAEKF")
TUNED = {"q_omega": 0.25, "r": 0.01}
FLOOR = {"floor_policy": "nominal-scaled-v1"}
RMS = {"amplitude_policy": "rms-start-v1"}
OPTIONS: dict[str, dict[str, str]] = {
    "base": {},
    "shipped": {},
    "floor": FLOOR,
    "rms": RMS,
    "both": FLOOR | RMS,
}
PRIMARY = ("base", "floor", "rms", "both")
DEFAULT = ("shipped", "floor", "rms", "both")
KEY = ("group", "method", "nominal", "condition", "stratum", "block", "arm", "start")
CHECK_SEED, CHECK_INPUTS = 341, 24
Row = dict[str, Any]


def check_protocol() -> None:
    text = PROTOCOL.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest() != LOCK:
        raise ValueError("The registered protocol changed")


# Inputs.


class Draw(NamedTuple):
    phase: float
    peak: float
    offset: float
    normals: Any


def draw(split: int, stratum: int, block: int) -> Draw:
    """Phase quadrant and peak tercile come from the stratum. The rest is random."""
    if not 0 <= stratum < STRATA:
        raise ValueError("stratum must be in 0..11")
    quadrant, tercile = divmod(stratum, 3)
    rng = np.random.default_rng([split, stratum, block])
    phase = -math.pi + (quadrant + rng.uniform()) * math.pi / 2
    peak = 0.65 + (tercile + rng.uniform()) * 0.2
    offset = -2 + 4 * rng.uniform()
    return Draw(phase, peak, offset, rng.standard_normal(N))


def truth_hz(d: Draw, nominal: int, condition: str) -> float:
    return nominal - 7 + d.offset / 2 if condition == "low" else nominal + d.offset


def signal(d: Draw, nominal: int, condition: str) -> Any:
    if condition not in ("tone", *CONDITIONS):
        raise ValueError("Unknown condition")
    n = np.arange(N)
    angle = d.phase + 2 * np.pi * truth_hz(d, nominal, condition) * n / FS
    v = d.peak * np.sin(angle)
    if condition == "harmonic":
        v = v + 0.1 * d.peak * np.sin(3 * angle)
    if condition == "sag":
        v = np.where(n < 1_000, v, 0.5 * v)
    level = 10 if condition == "snr20" else 100
    v = v + d.peak / (level * math.sqrt(2)) * d.normals
    if condition == "dc":
        v = v + 0.1
    return np.where(n < 300, 0.0, v) if condition == "onset" else v


# Filters.


def track(
    method: str,
    config: Row,
    voltage: Any,
    amplitude: Any = None,
) -> tuple[Any, Any]:
    """Internal frequency and validity. `amplitude` is the #279 study intervention."""
    est: Any = EstimatorRegistry.build(method, {"fs": float(FS), **config})
    hz, valid = np.empty(len(voltage)), np.zeros(len(voltage), dtype=bool)
    for n, sample in enumerate(voltage):
        if amplitude is not None:
            est._A = float(amplitude[n])
        out = est.update(float(sample), n / FS)
        hz[n], valid[n] = out.frequency_hz, out.valid
    return hz, valid


def trials(split: int, block: int) -> Iterator[tuple[str, str, str, str, str]]:
    """(group, method, condition, arm, start) of one input block."""
    if split == STRESS:
        for condition in CONDITIONS:
            for arm in PRIMARY:
                yield "tuned", "UKF", condition, arm, "nominal"
            for arm in ("shipped", "both"):
                yield "default", "UKF", condition, arm, "nominal"
        return
    for arm, start in itertools.product(PRIMARY, STARTS):
        yield "tuned", "UKF", "tone", arm, start
    if block < FEW_BLOCKS:
        for method, arm, start in itertools.product(FILTERS, DEFAULT, STARTS):
            yield "default", method, "tone", arm, start


def one_input(job: tuple[int, ...]) -> tuple[list[Row], list[Row]]:
    """Every registered trial on the voltages of one draw and nominal."""
    split, stratum, block, nominal = job
    d = draw(split, stratum, block)
    rows, seen = [], {}
    for group, method, condition, arm, start in trials(split, block):
        if condition not in seen:
            seen[condition] = signal(d, nominal, condition)
        v, truth = seen[condition], truth_hz(d, nominal, condition)
        hz, valid = track(
            method,
            {
                **(TUNED if group == "tuned" else {}),
                **OPTIONS[arm],
                "nominal_hz": float(nominal),
                "initial_hz": nominal + STARTS[start],
            },
            v,
            (
                rms_amplitude(v, nominal)
                if arm in PRIMARY[:2] and group == "tuned"
                else None
            ),
        )
        result = base279.score(hz, valid, truth)
        floor = nominal / 2 if arm in ("floor", "both") else 20.0
        names = ("captured", "usable_ms", "wrong_valid_ms", "valid", "rmse_hz")
        values = (group, method, nominal, condition, stratum, block, arm, start)
        rows.append(
            {
                **dict(zip(KEY, values, strict=True)),
                **{k: result[k] for k in names},
                "peak_hz": result["peak_hz"],
                "touched_floor": int((hz <= floor + 1e-9).any()),
                "tail_hz": float(np.median(hz[base279.TAIL])),
            },
        )
    inputs = [
        {
            "split": split,
            "stratum": stratum,
            "block": block,
            "nominal": nominal,
            "condition": condition,
            "sha256": hashlib.sha256(v.astype("<f8").tobytes()).hexdigest(),
        }
        for condition, v in seen.items()
    ]
    return rows, inputs


def confirm(folder: Path, splits: Sequence[tuple[int, int]], workers: int) -> None:
    check_protocol()
    folder.mkdir(parents=True, exist_ok=False)
    jobs = registered_jobs(splits)
    begin, rows, inputs = time.perf_counter(), [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (part, hashes) in enumerate(pool.map(one_input, jobs), 1):
            rows += part
            inputs += hashes
            if i % 120 == 0:
                print(
                    f"{i}/{len(jobs)} {time.perf_counter() - begin:.0f} s",
                    flush=True,
                )
    base279.write_csv(folder / "trials.csv.gz", rows)
    base279.write_csv(folder / "inputs.csv.gz", inputs)
    earlier = {
        r["sha256"] for r in base279.read_csv(base279.EVIDENCE / "inputs.csv.gz")
    }
    digests = {r["sha256"] for r in inputs}
    manifest = {
        "protocol_sha256": LOCK,
        "splits": [list(x) for x in splits],
        "inputs": len(inputs),
        "distinct_inputs": len(digests),
        "inputs_shared_with_279": len(digests & earlier),
        "trials": len(rows),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "platform": platform.system(),
        "workers": workers,
        "seconds": round(time.perf_counter() - begin, 1),
    }
    text = json.dumps(manifest, indent=2) + "\n"
    (folder / "manifest.json").write_text(text, encoding="utf8", newline="\n")


# Statistics.


def paired(values: dict[int, list[float]], name: str) -> Row:
    """Summary of block differences with a bootstrap drawn within each stratum."""
    parts = [np.array(values[s]) for s in sorted(values)]
    keys = ("mean", "low", "high", "median", "min", "max")
    if not parts:
        return {f"{name}_pairs": 0, **{f"{name}_{k}": None for k in keys}}
    flat = np.concatenate(parts)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    total = sum(
        x[rng.integers(len(x), size=(2_000, len(x)))].sum(axis=1) for x in parts
    )
    low, high = np.percentile(total / len(flat), [2.5, 97.5])
    stats = (flat.mean(), low, high, np.median(flat), flat.min(), flat.max())
    return {
        f"{name}_pairs": len(flat),
        **{f"{name}_{k}": float(x) for k, x in zip(keys, stats, strict=True)},
    }


def pool_row(rows: Sequence[Row]) -> Row:
    held = [r for r in rows if r["captured"] == "1"]
    low, high = base279.wilson(len(held), len(rows))
    strata: dict[int, int] = defaultdict(int)
    for r in rows:
        strata[int(r["stratum"])] += r["captured"] == "1"
    worst = min(strata, key=lambda s: strata[s])
    usable = base279.numbers(rows, "usable_ms")
    lost = [float(r["tail_hz"]) for r in rows if r["captured"] != "1"]
    return {
        "trials": len(rows),
        "captured": len(held),
        "lost": len(lost),
        "capture_low": low,
        "capture_high": high,
        "worst_stratum": worst,
        "worst_captured": strata[worst],
        **base279.summary(base279.numbers(held, "rmse_hz"), "rmse_hz"),
        **base279.summary(usable, "usable_ms"),
        "usable_never": len(rows) - len(usable),
        "wrong_valid_max_ms": max(base279.numbers(rows, "wrong_valid_ms")),
        "touched_floor": sum(r["touched_floor"] == "1" for r in rows),
        "lost_tail_min_hz": min(lost, default=None),
        "lost_tail_max_hz": max(lost, default=None),
    }


Arm = tuple[str, str]


def comparisons(group: str, condition: str) -> list[tuple[Arm, Arm]]:
    """(arm, start) pairs, always option minus reference."""
    arms = PRIMARY if group == "tuned" else DEFAULT
    if condition != "tone":
        if group == "default":
            return [(("both", "nominal"), ("shipped", "nominal"))]
        return [((a, "nominal"), ("base", "nominal")) for a in arms[1:]]
    out = [((a, s), (arms[0], s)) for a in arms[1:] for s in STARTS]
    if group == "tuned":
        extra = (("both", "floor"), ("both", "rms"), ("floor", "rms"))
        out += [((a, s), (b, s)) for a, b in extra for s in STARTS]
        out += [((a, s), (a, "nominal")) for a in arms for s in ("below", "above")]
    return out


def contrast(left: dict[Any, Row], right: dict[Any, Row]) -> Row:
    if left.keys() != right.keys():
        raise ValueError("Unpaired trials")
    hit = [(left[k]["captured"], right[k]["captured"]) for k in left]
    gained, lost = hit.count(("1", "0")), hit.count(("0", "1"))
    diff, low, high = base279.paired_proportions(gained, lost, len(hit))
    error: dict[int, list[float]] = defaultdict(list)
    wait: dict[int, list[float]] = defaultdict(list)
    for k, a in left.items():
        b = right[k]
        if a["captured"] == b["captured"] == "1":
            error[int(k[0])].append(1000 * (float(a["rmse_hz"]) - float(b["rmse_hz"])))
        if a["usable_ms"] != "" and b["usable_ms"] != "":
            wait[int(k[0])].append(float(a["usable_ms"]) - float(b["usable_ms"]))
    return {
        "blocks": len(hit),
        "gained": gained,
        "newly_lost": lost,
        "newly_lost_high": base279.wilson(lost, len(hit))[1],
        "capture_difference": diff,
        "capture_low": low,
        "capture_high": high,
        **paired(error, "rmse_mhz"),
        **paired(wait, "usable_ms"),
    }


def reduce(folder: Path) -> dict[str, list[Row]]:
    """All tables follow from the stored trials."""
    cells: dict[tuple[str, ...], dict[Any, Row]] = defaultdict(dict)
    names = ("group", "method", "nominal", "condition", "arm", "start")
    for r in base279.read_csv(folder / "trials.csv.gz"):
        cells[tuple(r[k] for k in names)][r["stratum"], r["block"]] = r
    pool = [
        {**dict(zip(names, key, strict=True)), **pool_row(list(rows.values()))}
        for key, rows in cells.items()
    ]
    compared = []
    for head in dict.fromkeys(key[:4] for key in cells):
        for a, b in comparisons(head[0], head[3]):
            compared.append(
                {
                    **dict(zip(names[:4], head, strict=True)),
                    "a": "/".join(a),
                    "b": "/".join(b),
                    **contrast(cells[(*head, *a)], cells[(*head, *b)]),
                },
            )
    return {
        "pool.csv": pool,
        "contrasts.csv": compared,
        "hypotheses.csv": hypotheses(compared),
    }


def sign(low: float, high: float) -> str:
    return "above" if low > 0 else "below" if high < 0 else "undecided"


def hypotheses(compared: Sequence[Row]) -> list[Row]:
    """The registered rules. `worst` is the cell value that decides."""
    find = {
        (r["nominal"], r["a"], r["b"]): r
        for r in compared
        if r["group"] == "tuned" and r["condition"] == "tone"
    }
    cells = [(str(n), s) for n in NOMINALS for s in STARTS]
    out: list[Row] = []

    def add(name: str, option: str, ok: bool | str, detail: str) -> None:
        result = ok if isinstance(ok, str) else "supported" if ok else "not supported"
        out.append(
            {"hypothesis": name, "option": option, "result": result, "detail": detail},
        )

    def capture(row: Row) -> str:
        values = (row["capture_difference"], row["capture_low"], row["capture_high"])
        return "{:+.4f} [{:+.4f}, {:+.4f}]".format(*values)

    for name, arm in (("H1", "floor"), ("H2", "rms")):
        rows = [find["60", f"{arm}/{s}", f"base/{s}"] for s in ("below", "nominal")]
        detail = "; ".join(map(capture, rows))
        add(name, arm, all(r["capture_low"] > 0 for r in rows), detail)
    for arm in PRIMARY[1:]:
        rows = [find[n, f"{arm}/{s}", f"base/{s}"] for n, s in cells]
        detail = " ".join(str(r["newly_lost"]) for r in rows)
        add("H3", arm, all(r["newly_lost_high"] <= 0.01 for r in rows), detail)
    for arm in PRIMARY[1:]:
        rows = [find[n, f"{arm}/{s}", f"base/{s}"] for n, s in cells]
        ends = [abs(r[f"rmse_mhz_{k}"]) for r in rows for k in ("low", "high")]
        add("H4", arm, max(ends) <= 1, f"largest limit {max(ends):.3g} mHz")
    for n in map(str, NOMINALS):
        row = find[n, "rms/nominal", "base/nominal"]
        detail = f"{n} Hz: {row['usable_ms_mean']:+.2f} "
        detail += f"[{row['usable_ms_low']:+.2f}, {row['usable_ms_high']:+.2f}] ms"
        add("H5", "rms", row["usable_ms_high"] <= 1000 / int(n), detail)
    row = find["60", "base/above", "base/nominal"]
    add("H6", "base", row["capture_low"] > 0, capture(row))
    row = find["60", "floor/below", "rms/below"]
    side = sign(row["capture_low"], row["capture_high"])
    add("H7", "floor minus rms", side, capture(row))
    rows = [r for r in compared if r["group"] == "default" and r["condition"] == "tone"]
    lost = [r["newly_lost"] for r in rows]
    add("H8", "all", not any(lost), f"{sum(map(bool, lost))} of {len(lost)} cells lose")
    trend = [find[n, f"rms/{s}", f"base/{s}"]["capture_high"] for n, s in cells]
    keep = out[1]["result"] == "supported" and min(trend) >= 0
    add("rule", "keep rms-start-v1", "yes" if keep else "no", "")
    for arm, gain in (("floor", 0), ("rms", 1)):
        won = out[gain]["result"] == "supported"
        costs = [
            r["result"] == "supported"
            for r in out
            if r["hypothesis"] in ("H3", "H4") and r["option"] == arm
        ]
        label = "supported" if all(costs) else "trade"
        add("label", arm, label if won else "no demonstrated gain", "")
    return out


# Identity with the previous revision.

PROBE = """
import hashlib, json, sys
import numpy as np
from openfreqbench.estimators.registry import EstimatorRegistry as R
rng = np.random.default_rng(341)
t = np.arange(SAMPLES) / 10000
wave = lambda f, a, p: a * np.sin(2 * np.pi * f * t + p)
inputs = {
    "tone": wave(59.5, 0.8, 1.9) + 0.005 * rng.standard_normal(t.size),
    "fifty": wave(50.3, 1.2, -2.0) + 0.05 * rng.standard_normal(t.size) + 0.1,
    "silence": np.where(t < 0.04, 0.0, wave(60, 1.0, 0.4)),
    "gap": np.where(np.arange(t.size) == t.size // 2, np.nan, wave(60, 1.0, 0.0)),
}
out = {}
for name in R.list_names():
    for label, v in inputs.items():
        est = R.build(name)
        h = hashlib.sha256()
        h.update(str(est.structural_latency_samples()).encode())
        for _ in range(2):
            try:
                for i, x in enumerate(v):
                    o = est.update(float(x), i / 10000)
                    h.update(np.array([o.frequency_hz, o.valid,
                        np.nan if o.phase_rad is None else o.phase_rad,
                        np.nan if o.amplitude_pu is None else o.amplitude_pu,
                    ], dtype=float).tobytes())
            except Exception as error:
                h.update(repr(error).encode())
            est.reset()
        try:
            h.update(np.asarray(est.run(v), dtype=float).tobytes())
        except Exception as error:
            h.update(repr(error).encode())
        out[f"{name}/{label}"] = h.hexdigest()
print(json.dumps(out))
"""


def outputs(source: Path, samples: int) -> dict[str, str]:
    """Digest of the default outputs of every estimator registered in one tree."""
    head = f"import sys; sys.path.insert(0, {str(source)!r}); SAMPLES = {samples}"
    code = f"{head}\n{PROBE}"
    text = subprocess.check_output([sys.executable, "-c", code], text=True)
    return dict(json.loads(text.splitlines()[-1]))


def identity(revision: str = BASELINE, samples: int = 1_500) -> int:
    """Compare every registered estimator with the previous revision, bit by bit.

    A later deliberate change of a default must move ``BASELINE``.
    """
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder) / "tree"
        export_tree(ROOT, tree, revision, ("src/openfreqbench",))
        sources = (tree / "src", ROOT / "src")
        with ThreadPoolExecutor(2) as pool:
            before, after = pool.map(outputs, sources, (samples, samples))
    changed = sorted(k for k in before if before[k] != after.get(k))
    if changed:
        raise ValueError(f"Default outputs changed: {changed}")
    return len(before)


# Files.


def write_tables(folder: Path) -> None:
    for name, rows in reduce(folder).items():
        base279.write_csv(folder / name, rows)


def registered_jobs(splits: Sequence[tuple[int, int]]) -> list[tuple[int, ...]]:
    return [
        (split, stratum, block, nominal)
        for split, blocks in splits
        for block in range(blocks)
        for stratum in range(STRATA)
        for nominal in NOMINALS
    ]


def check(folder: Path = EVIDENCE, workers: int = 6) -> list[str]:
    """Rebuild every table and repeat a fixed random subset of the draws."""
    check_protocol()
    problems = []
    for name, rows in reduce(folder).items():
        found = base279.differences(base279.read_csv(folder / name), rows, 1e-6)
        problems += [f"{name}: {x}" for x in found]
    stored = {
        tuple(r[k] for k in KEY): r for r in base279.read_csv(folder / "trials.csv.gz")
    }
    jobs = registered_jobs([(CONFIRMATION, BLOCKS), (STRESS, FEW_BLOCKS)])
    picks = np.random.default_rng(CHECK_SEED).choice(len(jobs), CHECK_INPUTS, False)
    chosen = [jobs[i] for i in sorted(picks)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        repeated = list(pool.map(one_input, chosen))
    for job, (rows, _) in zip(chosen, repeated, strict=True):
        old = [stored[tuple(str(r[k]) for k in KEY)] for r in rows]
        problems += [f"{job}: {x}" for x in base279.differences(old, rows, 1e-4)]
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", nargs="?", choices=("confirm", "tables"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--development", type=int, metavar="BLOCKS")
    parser.add_argument("--identity", nargs="?", const=BASELINE, metavar="COMMIT")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.identity:
        print(f"{identity(args.identity)} default outputs are bit-identical")
        return 0
    if args.check:
        problems = check(args.output or EVIDENCE, args.workers)
        print("\n".join(problems) or "The tables match the stored trials.")
        return int(bool(problems))
    if args.step is None or args.output is None:
        parser.error("give a step and --output, --check or --identity")
    if args.step == "confirm":
        splits = [(CONFIRMATION, BLOCKS), (STRESS, FEW_BLOCKS)]
        if args.development:
            splits = [(DEVELOPMENT, args.development)]
        confirm(args.output, splits, args.workers)
    write_tables(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
