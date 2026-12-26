"""Capture of the two-state Kalman filters with matched and off-nominal startup (#279)."""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
import csv
import functools
import gzip
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
import platform
import sys
import time
from typing import Any, NamedTuple

import numpy as np
from scipy.stats import norm
from scripts import ukf_decimal279 as decimal_ukf
from scripts.kalman212 import inputs as inputs212, rms_amplitude

from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs/next/protocols/capture279.json"
LOCK = "f29361681a95e2cc318c3fc2ad4cdd5b3ee6e5a085dc9cac18d36a56e511060e"
ARCHIVE = ROOT / "docs/next/evidencia/kalman212"
EVIDENCE = ROOT / "docs/next/evidencia/capture279"
CFG = json.loads(PROTOCOL.read_text(encoding="utf8"))

FS = 10_000
N = 5_000
STARTUP = 333
SCORE = slice(2_000, N)
TAIL = slice(4_000, N)
CAPTURE_HZ = 5.0
USABLE_HZ = 0.1
USABLE_WIDE_HZ = 1.0
USABLE_RUN = 200
SHARED_MIN = 2_850
CHECKED = ((0, 60), (7, 50))  # Inputs repeated by --check, block 0.
BLOCKS = 60
STRATA = 12
CONFIRMATION, DEVELOPMENT = 279_200, 279_100
BOOTSTRAP_SEED = 2_792_026
NOMINALS = (50, 60)
NOISES = ("clean", "snr40")
STARTS = ("matched", "off")
METHODS = ("UKF", "CKF", "EKF_Freq")
ARMS = ("original", "rms", "tuned", "tuned_rms")
TUNED = {"UKF": (0.25, 0.01), "CKF": (1.0, 0.1), "EKF_Freq": (1.0, 0.1)}
ORIGINAL = (1.0, 0.01)
ARM_PAIRS = (
    ("rms", "original"),
    ("tuned", "original"),
    ("tuned_rms", "original"),
    ("tuned_rms", "rms"),
)
Z = float(norm.ppf(0.975))
Row = dict[str, Any]


def check_protocol() -> None:
    text = PROTOCOL.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest() != LOCK:
        raise ValueError("The registered protocol changed")


# Inputs.


class Draw(NamedTuple):
    phase: float
    peak: float
    normals: Any


def draw(split: int, stratum: int, block: int) -> Draw:
    """Phase quadrant and peak tercile come from the stratum. The rest is random."""
    if not 0 <= stratum < STRATA:
        raise ValueError("stratum must be in 0..11")
    quadrant, tercile = divmod(stratum, 3)
    rng = np.random.default_rng([split, stratum, block])
    phase = -math.pi + (quadrant + rng.uniform()) * math.pi / 2
    peak = 0.65 + (tercile + rng.uniform()) * 0.2
    return Draw(phase, peak, rng.standard_normal(N))


def signal(d: Draw, nominal: int, noise: str) -> Any:
    hz = nominal - 0.5
    v = d.peak * np.sin(d.phase + 2 * np.pi * hz * np.arange(N) / FS)
    if noise == "snr40":
        return v + d.peak / (100 * math.sqrt(2)) * d.normals
    if noise != "clean":
        raise ValueError("Unknown noise")
    return v


def start_hz(nominal: int, start: str) -> float:
    if start not in STARTS:
        raise ValueError("Unknown initial state")
    return float(nominal if start == "matched" else 110 - nominal)


# Filters.


class Output(NamedTuple):
    """Internal frequency before the mask, validity flag and state invariants."""

    hz: Any
    valid: Any
    sound: bool


def track(
    method: str,
    pair: tuple[float, float],
    voltage: Any,
    amplitude: Any = None,
    initial_hz: float | None = None,
    initial_phase: float | None = None,
) -> Output:
    """Run a shipped filter. The study arms only overwrite its state from outside.

    `amplitude` replaces the peak used by each prediction. With the three
    optional arguments left out this is the registered estimator.
    """
    q, r = pair
    est: Any = EstimatorRegistry.build(method, {"fs": float(FS), "q_omega": q, "r": r})
    if initial_hz is not None:
        est._x[1] = 2.0 * math.pi * initial_hz
    if initial_phase is not None:
        # The first update predicts one period ahead.
        est._x[0] = initial_phase - est._x[1] / FS
    hz = np.full(len(voltage), np.nan)
    valid = np.zeros(len(voltage), dtype=bool)
    sound = True
    for n, sample in enumerate(voltage):
        if amplitude is not None:
            est._A = float(amplitude[n])
        out = est.update(float(sample), n / FS)
        hz[n], valid[n] = out.frequency_hz, out.valid
        p00, p01, p10, p11 = est._P.ravel().tolist()
        sound = sound and (
            math.isfinite(out.frequency_hz)
            and p00 > 0
            and p11 > 0
            and p00 * p11 - p01 * p10 > 0
            and abs(p01 - p10) <= 1e-9 * math.sqrt(p00 * p11)
        )
    return Output(hz, valid, sound)


def arm_output(
    method: str,
    arm: str,
    start: str,
    nominal: int,
    v: Any,
    rms: Any,
) -> Output:
    return track(
        method,
        TUNED[method] if arm.startswith("tuned") else ORIGINAL,
        v,
        rms if arm.endswith("rms") else None,
        start_hz(nominal, start),
    )


# Definitions.


def runs(ok: Any) -> tuple[Any, Any]:
    """Starts and lengths of the True stretches."""
    edges = np.diff(np.r_[0, np.asarray(ok, dtype=int), 0])
    first = np.flatnonzero(edges == 1)
    return first, np.flatnonzero(edges == -1) - first


def first_usable(good: Any) -> int | None:
    first, length = runs(good)
    hits = first[length >= USABLE_RUN]
    return int(hits[0]) if len(hits) else None


def score(hz: Any, valid: Any, truth: float) -> Row:
    """Apply the registered definitions to one trial. Times are in ms."""
    valid = np.asarray(valid, dtype=bool) & np.isfinite(hz)
    error = np.abs(np.where(valid, hz, np.nan) - truth)
    near = valid & (error <= CAPTURE_HZ)
    first, _ = runs(near)
    final = int(first[-1]) if len(first) and near[-1] else None
    usable = first_usable(valid & (error <= USABLE_HZ))
    wide = first_usable(valid & (error <= USABLE_WIDE_HZ))
    inside = error[SCORE][valid[SCORE]]
    silent = runs(~valid[STARTUP:])[1]
    return {
        "captured": int(near[SCORE].all()),
        "capture_ms": None if final is None else final / 10,
        "usable_ms": None if usable is None else usable / 10,
        "usable_wide_ms": None if wide is None else wide / 10,
        "lost_after": int(usable is not None and not near[usable:].all()),
        "abstention_ms": int((~valid[STARTUP:]).sum()) / 10,
        "longest_abstention_ms": int(silent.max(initial=0)) / 10,
        "abstention_scored_ms": int((~valid[SCORE]).sum()) / 10,
        "wrong_valid_ms": int((valid & ~near)[STARTUP:].sum()) / 10,
        "valid": len(inside),
        "rmse_hz": float(np.sqrt(np.mean(inside**2))) if len(inside) else None,
        "peak_hz": float(inside.max()) if len(inside) else None,
    }


def trajectory_class(hz: Any, truth: float) -> str:
    middle = float(np.median(hz[TAIL]))
    if not math.isfinite(middle):
        return "nonfinite"
    if middle < 40:
        return "low"
    if middle > 80:
        return "high"
    return "recovered" if abs(middle - truth) <= CAPTURE_HZ else "false"


def shared_rmse(a: Output, b: Output, truth: float) -> Row:
    both = (a.valid & b.valid)[SCORE]
    count = int(both.sum())
    if not count:
        return {"shared": 0, "a_hz": None, "b_hz": None}
    a_hz, b_hz = (
        float(np.sqrt(np.mean((x.hz[SCORE][both] - truth) ** 2))) for x in (a, b)
    )
    return {"shared": count, "a_hz": a_hz, "b_hz": b_hz}


# Confirmation.


def contrasts() -> list[tuple[str, tuple[str, str], tuple[str, str]]]:
    """(method, (arm, start), (arm, start)), always first minus second."""
    out = []
    for method in METHODS:
        for a, b in ARM_PAIRS:
            out += [(method, (a, start), (b, start)) for start in STARTS]
        out += [(method, (arm, "matched"), (arm, "off")) for arm in ARMS]
    return out


def one_input(job: tuple[int, int, int, int, str]) -> tuple[list[Row], ...]:
    """Every method, arm and initial state on one voltage record."""
    split, stratum, block, nominal, noise = job
    v = signal(draw(split, stratum, block), nominal, noise)
    rms = rms_amplitude(v, nominal)
    truth = nominal - 0.5
    key = {"nominal": nominal, "noise": noise, "stratum": stratum, "block": block}
    outputs, rows, lost = {}, [], []
    for method, arm, start in itertools.product(METHODS, ARMS, STARTS):
        out = arm_output(method, arm, start, nominal, v, rms)
        outputs[method, arm, start] = out
        name = {**key, "method": method, "arm": arm, "start": start}
        result = score(out.hz, out.valid, truth)
        rows.append({**name, **result, "sound": int(out.sound)})
        if not result["captured"]:
            bins = out.hz.reshape(50, 100).mean(axis=1)
            lost.append(
                {
                    **name,
                    "class": trajectory_class(out.hz, truth),
                    **{f"hz_{10 * i}ms": float(x) for i, x in enumerate(bins)},
                },
            )
    partial = []
    for method, a, b in contrasts():
        first, second = outputs[(method, *a)], outputs[(method, *b)]
        # With every scored sample valid in both, the marginal RMSE already is paired.
        if not (first.valid & second.valid)[SCORE].all():
            partial.append(
                {
                    **key,
                    "method": method,
                    "a": "/".join(a),
                    "b": "/".join(b),
                    **shared_rmse(first, second, truth),
                },
            )
    digest = hashlib.sha256(v.astype("<f8").tobytes()).hexdigest()
    return rows, partial, lost, [{**key, "sha256": digest}]


def fmt(value: Any) -> Any:
    if value is None:
        return ""
    return f"{value:.7g}" if isinstance(value, float) else value


def write_csv(path: Path, rows: Sequence[Row]) -> None:
    """Fixed line ends and no gzip timestamp, so equal tables give equal bytes."""
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: fmt(v) for k, v in row.items()} for row in rows)
    data = text.getvalue().encode()
    path.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)


def read_csv(path: Path) -> list[Row]:
    raw = path.read_bytes()
    text = (gzip.decompress(raw) if path.suffix == ".gz" else raw).decode()
    return list(csv.DictReader(io.StringIO(text)))


def confirm(folder: Path, split: int, blocks: int, workers: int) -> None:
    check_protocol()
    folder.mkdir(parents=True, exist_ok=False)
    jobs = list(
        itertools.product([split], range(STRATA), range(blocks), NOMINALS, NOISES),
    )
    begin = time.perf_counter()
    tables: tuple[list[Row], ...] = ([], [], [], [])
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, result in enumerate(pool.map(one_input, jobs, chunksize=2), 1):
            for table, part in zip(tables, result, strict=True):
                table.extend(part)
            if i % 240 == 0:
                print(
                    f"{i}/{len(jobs)} {time.perf_counter() - begin:.0f} s",
                    flush=True,
                )
    hashes = [row["sha256"] for row in tables[3]]
    archived = {row["sha256"] for row in read_csv(ARCHIVE / "results.csv.gz")}
    archived |= {row["sha256"] for row in read_csv(ARCHIVE / "calibration.csv.gz")}
    if len(set(hashes)) != len(jobs) or archived & set(hashes):
        raise ValueError("Repeated input")
    names = ("trials.csv.gz", "partial.csv.gz", "trajectories.csv.gz", "inputs.csv.gz")
    for name, table in zip(names, tables, strict=True):
        if table:
            write_csv(folder / name, table)
    manifest = {
        "protocol_sha256": LOCK,
        "split": split,
        "blocks_per_stratum": blocks,
        "inputs": len(jobs),
        "trials": len(tables[0]),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "platform": platform.system(),
        "workers": workers,
        "seconds": round(time.perf_counter() - begin, 1),
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )


# Statistics.


def wilson(count: int, total: int) -> tuple[float, float]:
    p = count / total
    scale = 1 + Z**2 / total
    centre = (p + Z**2 / (2 * total)) / scale
    half = Z * math.sqrt(p * (1 - p) / total + Z**2 / (4 * total**2)) / scale
    return max(0.0, centre - half), min(1.0, centre + half)


def paired_proportions(
    only_a: int,
    only_b: int,
    total: int,
) -> tuple[float, float, float]:
    """Difference a - b and the Bonett-Price adjusted Wald interval."""
    a, b = (only_a + 1) / (total + 2), (only_b + 1) / (total + 2)
    half = Z * math.sqrt((a + b - (a - b) ** 2) / (total + 2))
    return (
        (only_a - only_b) / total,
        max(-1.0, a - b - half),
        min(1.0, a - b + half),
    )


@functools.cache
def _weights(sizes: tuple[int, ...]) -> Any:
    """Resampled block counts, drawn within each stratum."""
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    parts = [rng.multinomial(n, np.full(n, 1 / n), size=2_000) for n in sizes if n]
    return np.concatenate(parts, axis=1)


def paired_mean(values: dict[int, list[float]], total: int) -> Row:
    """Stratified summary of block differences, withheld under 95 % of blocks."""
    strata = [values.get(s, []) for s in sorted(values)]
    flat = np.array([x for part in strata for x in part])
    out: Row = {"pairs": len(flat), "mean": None, "low": None, "high": None}
    out |= {"median": None, "maximum": None}
    if len(flat) < 0.95 * total:
        return out
    means = _weights(tuple(len(part) for part in strata)) @ flat / len(flat)
    low, high = np.percentile(means, [2.5, 97.5])
    return out | {
        "mean": float(flat.mean()),
        "low": float(low),
        "high": float(high),
        "median": float(np.median(flat)),
        "maximum": float(flat.max()),
    }


def summary(values: Sequence[float], name: str) -> Row:
    x = np.asarray(values)
    stats = (np.mean, np.median, np.max)
    labels = ("mean", "median", "max")
    return {
        f"{name}_{label}": float(f(x)) if len(x) else None
        for label, f in zip(labels, stats, strict=True)
    }


def number(row: Row, name: str) -> float | None:
    return float(row[name]) if row[name] != "" else None


def numbers(rows: Iterable[Row], name: str) -> list[float]:
    return [float(row[name]) for row in rows if row[name] != ""]


def cell_summary(rows: Sequence[Row]) -> Row:
    total = len(rows)
    held = [row for row in rows if row["captured"] == "1"]
    low, high = wilson(len(held), total)
    usable = numbers(rows, "usable_ms")
    ranked = sorted(usable + [math.inf] * (total - len(usable)))
    middle = (ranked[(total - 1) // 2] + ranked[total // 2]) / 2
    return {
        "trials": total,
        "captured": len(held),
        "capture_low": low,
        "capture_high": high,
        **summary(numbers(held, "rmse_hz"), "rmse_hz"),
        **summary(usable, "usable_ms"),
        "usable_never": total - len(usable),
        "usable_median_all_ms": middle if math.isfinite(middle) else None,
        "usable_wide_never": sum(row["usable_wide_ms"] == "" for row in rows),
        "lost_after": sum(row["lost_after"] == "1" for row in rows),
        **summary(numbers(rows, "abstention_ms"), "abstention_ms"),
        "abstaining": sum(float(row["abstention_ms"]) > 0 for row in rows),
        "wrong_valid_max_ms": max(numbers(rows, "wrong_valid_ms")),
        "unsound": sum(row["sound"] != "1" for row in rows),
    }


def reduce(folder: Path) -> dict[str, list[Row]]:
    """All tables follow from the stored trials."""
    trials = read_csv(folder / "trials.csv.gz")
    path = folder / "partial.csv.gz"
    partial = {
        tuple(
            r[k] for k in ("nominal", "noise", "stratum", "block", "method", "a", "b")
        ): r
        for r in (read_csv(path) if path.exists() else [])
    }
    cells: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for row in trials:
        cells[
            tuple(row[k] for k in ("nominal", "noise", "method", "arm", "start"))
        ].append(row)
    strata, pool = [], []
    for key, rows in cells.items():
        names = dict(
            zip(("nominal", "noise", "method", "arm", "start"), key, strict=True),
        )
        parts = defaultdict(list)
        for row in rows:
            parts[int(row["stratum"])].append(row)
        inner = [
            {
                **names,
                "stratum": s,
                "quadrant": s // 3,
                "tercile": s % 3,
                **cell_summary(p),
            }
            for s, p in sorted(parts.items())
        ]
        worst = min(inner, key=lambda row: row["captured"] / row["trials"])
        strata += inner
        pool.append(
            {
                **names,
                **cell_summary(rows),
                "worst_stratum": worst["stratum"],
                "worst_captured": worst["captured"],
                "worst_trials": worst["trials"],
            },
        )
    compared = []
    for nominal, noise in itertools.product(map(str, NOMINALS), NOISES):
        for method, a, b in contrasts():
            left, right = (
                {
                    (r["stratum"], r["block"]): r
                    for r in cells[(nominal, noise, method, *arm)]
                }
                for arm in (a, b)
            )
            if left.keys() != right.keys():
                raise ValueError("Unpaired trials")
            hit = [(left[k]["captured"], right[k]["captured"]) for k in left]
            only = hit.count(("1", "0")), hit.count(("0", "1"))
            delta: dict[int, list[float]] = defaultdict(list)
            wait: dict[int, list[float]] = defaultdict(list)
            for k in left:
                name = (nominal, noise, *k, method, "/".join(a), "/".join(b))
                if name in partial:
                    row = partial[name]
                    if int(row["shared"]) < SHARED_MIN:
                        continue
                    delta[int(k[0])].append(float(row["a_hz"]) - float(row["b_hz"]))
                else:
                    delta[int(k[0])].append(
                        float(left[k]["rmse_hz"]) - float(right[k]["rmse_hz"]),
                    )
            for k in left:
                x, y = number(left[k], "usable_ms"), number(right[k], "usable_ms")
                if x is not None and y is not None:
                    wait[int(k[0])].append(x - y)
            diff, low, high = paired_proportions(*only, len(left))
            compared.append(
                {
                    "nominal": nominal,
                    "noise": noise,
                    "method": method,
                    "a": "/".join(a),
                    "b": "/".join(b),
                    "blocks": len(left),
                    "only_a": only[0],
                    "only_b": only[1],
                    "capture_difference": diff,
                    "capture_low": low,
                    "capture_high": high,
                    **{
                        f"rmse_{k}": v for k, v in paired_mean(delta, len(left)).items()
                    },
                    **{
                        f"usable_{k}": v
                        for k, v in paired_mean(wait, len(left)).items()
                    },
                },
            )
    return {
        "pool.csv": pool,
        "strata.csv": strata,
        "contrasts.csv": compared,
        "hypotheses.csv": hypotheses(compared, trials),
    }


def hypotheses(compared: Sequence[Row], trials: Sequence[Row]) -> list[Row]:
    find = {
        (r["nominal"], r["method"], r["a"], r["b"]): r
        for r in compared
        if r["noise"] == "snr40"
    }

    def verdict(row: Row, name: str, wanted: int) -> Row:
        mean = "difference" if name == "capture" else "mean"
        low, high = row[f"{name}_low"], row[f"{name}_high"]
        if low is None:
            result = "withheld"
        elif low <= 0 <= high:
            result = "not demonstrated"
        else:
            result = "supported" if (low > 0) == (wanted > 0) else "contradicted"
        return {
            "estimate": row[f"{name}_{mean}"],
            "low": low,
            "high": high,
            "result": result,
        }

    out = []

    def add(
        name: str,
        cell: tuple[str, str, str, str],
        metric: str,
        wanted: int,
    ) -> None:
        nominal, method, a, b = cell
        out.append(
            {
                "hypothesis": name,
                "nominal": nominal,
                "method": method,
                "a": a,
                "b": b,
                "metric": metric,
                **verdict(find[cell], metric, wanted),
            },
        )

    add("H1", ("60", "UKF", "tuned_rms/matched", "rms/matched"), "capture", -1)
    for hz in map(str, NOMINALS):
        add("H2", (hz, "UKF", "tuned_rms/matched", "tuned_rms/off"), "capture", 1)
    for method, hz, start in itertools.product(METHODS, map(str, NOMINALS), STARTS):
        add("H3", (hz, method, f"rms/{start}", f"original/{start}"), "rmse", -1)
    for hz in map(str, NOMINALS):
        add("H4", (hz, "UKF", "rms/matched", "rms/off"), "usable", -1)
    bad = sum(row["sound"] != "1" for row in trials)
    out.append(
        {
            "hypothesis": "H5",
            "nominal": "",
            "method": "all",
            "a": "",
            "b": "",
            "metric": "unsound trials",
            "estimate": bad,
            "low": None,
            "high": None,
            "result": "contradicted" if bad else "supported",
        },
    )
    return out


# Causes of a loss.


def interventions(
    v: Any,
    nominal: int,
    phase: float,
    peak: float,
    initial_hz: float,
) -> dict[str, Output]:
    """Change one thing at a time in the UKF tuned_rms arm. Uses the truth."""
    pair, rms = TUNED["UKF"], rms_amplitude(v, nominal)
    truth = nominal - 0.5
    known_peak = rms.copy()
    known_peak[: round(FS / nominal)] = peak
    base = functools.partial(track, "UKF", pair, v)
    return {
        "none": base(rms, initial_hz),
        "true_phase": base(rms, initial_hz, phase),
        "true_frequency": base(rms, truth),
        "true_state": base(rms, truth, phase),
        "true_first_cycle_peak": base(known_peak, initial_hz),
    }


def cause(
    outputs: dict[str, Output],
    truth: float,
    precise_capture: bool | None,
) -> str:
    """Registered rule. `precise_capture` is None when the 50-digit run was not made."""
    if not outputs["none"].sound or precise_capture:
        return "numerical"
    state = outputs["true_state"]
    return (
        "initialization"
        if score(state.hz, state.valid, truth)["captured"]
        else "tracking"
    )


def guard(hz: Any) -> Any:
    """Validity rule of the shipped filters, applied to a plain frequency list."""
    x = np.asarray(hz)
    return (np.arange(len(x)) >= STARTUP) & (x >= 40) & (x <= 80)


def leaves_band(hz: Any) -> float | None:
    """Start of the final stretch outside 40 to 80 Hz, in ms."""
    first, _ = runs((hz < 40) | (hz > 80))
    outside = len(first) and not 40 <= hz[-1] <= 80
    return float(first[-1]) / 10 if outside else None


def known_rows() -> list[Row]:
    rows = [
        row
        for row in read_csv(ARCHIVE / "results.csv.gz")
        if row["method"] == "UKF"
        and row["arm"] == "tuned_rms"
        and row["status"] != "ok"
    ]
    if len(rows) != 12:
        raise ValueError("Expected twelve archived failures")
    return rows


def known_failure(row: Row, exact: bool = True) -> Row:
    """Repeat one archived failure with both filters and classify it.

    The archived hash covers every bit, and the last bit of a sine depends on the
    mathematics library. `exact=False` skips it for reruns on other platforms.
    """
    nominal, slope, seed = (int(row[k]) for k in ("nominal", "slope", "seed"))
    v, reference, peak = inputs212(nominal, slope, row["noise"], seed)
    digest = hashlib.sha256(v.astype("<f8").tobytes()).hexdigest()
    if exact and digest != row["sha256"]:
        raise ValueError("The input differs from the archived one")
    phase = float(np.random.default_rng(seed).uniform(-np.pi, np.pi))
    outputs = interventions(v, nominal, phase, peak, 60.0)
    shipped = outputs["none"]
    if int(shipped.valid[SCORE].sum()) != int(row["valid"]):
        raise ValueError("The replay changed the archived valid count")
    q, r = TUNED["UKF"]
    precise = decimal_ukf.run(
        v,
        decimal_ukf.previous_cycle_peak(v, round(FS / nominal)),
        q=q,
        r=r,
    )
    precise_hz = np.array(precise.hz)

    def captured(hz: Any, valid: Any) -> int:
        near = valid & (np.abs(hz - reference) <= CAPTURE_HZ)
        return int(near[SCORE].all())

    hits = {f"capture_{k}": captured(o.hz, o.valid) for k, o in outputs.items()}
    precise_hit = captured(precise_hz, guard(precise_hz))
    rms = rms_amplitude(v, nominal)
    for method in ("CKF", "EKF_Freq"):
        other = track(method, TUNED["UKF"], v, rms)
        hits[f"capture_{method}_same_pair"] = captured(other.hz, other.valid)
    # Same order as `cause`, with the ramp reference of the archived study.
    if not shipped.sound or precise_hit:
        label = "numerical"
    else:
        label = "initialization" if hits["capture_true_state"] else "tracking"
    return {
        **{k: row[k] for k in ("nominal", "slope", "noise", "seed", "sha256")},
        "phase_rad": phase,
        "peak_pu": peak,
        "archived_valid": int(row["valid"]),
        "scored_min_hz": float(precise_hz[SCORE].min()),
        "scored_max_hz": float(precise_hz[SCORE].max()),
        "max_difference_hz": float(np.abs(precise_hz - shipped.hz).max()),
        "leaves_band_ms": leaves_band(precise_hz),
        "at_20hz_ms": float(np.flatnonzero(precise_hz <= 20.0)[0]) / 10,
        "weight_sum_error": precise.weight_sum_error,
        "mean_error": precise.mean_error,
        "covariance_error": precise.covariance_error,
        "min_innovation_variance": precise.min_innovation_variance,
        "min_variance": precise.min_variance,
        "min_determinant": precise.min_determinant,
        "max_normalized_innovation": precise.max_normalized_innovation,
        "shipped_sound": int(shipped.sound),
        "capture_50_digits": precise_hit,
        **hits,
        "cause": label,
    }


def known(folder: Path, workers: int) -> None:
    check_protocol()
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        write_csv(folder / "known.csv", list(pool.map(known_failure, known_rows())))


def diagnose_one(job: tuple[int, Row, bool]) -> Row:
    split, row, precise = job
    nominal, stratum, block = (int(row[k]) for k in ("nominal", "stratum", "block"))
    d = draw(split, stratum, block)
    v = signal(d, nominal, row["noise"])
    truth, initial = nominal - 0.5, start_hz(nominal, row["start"])
    outputs = interventions(v, nominal, d.phase, d.peak, initial)
    hit: bool | None = None
    if precise:
        q, r = TUNED["UKF"]
        peak = decimal_ukf.previous_cycle_peak(v, round(FS / nominal))
        hz = np.array(decimal_ukf.run(v, peak, q=q, r=r, start_hz=initial).hz)
        hit = bool(score(hz, guard(hz), truth)["captured"])
    return {
        **{k: row[k] for k in ("nominal", "noise", "start", "stratum", "block")},
        "phase_rad": d.phase,
        "peak_pu": d.peak,
        "capture_50_digits": None if hit is None else int(hit),
        **{
            f"capture_{k}": score(o.hz, o.valid, truth)["captured"]
            for k, o in outputs.items()
        },
        "cause": cause(outputs, truth, hit),
    }


def diagnose(folder: Path, workers: int) -> None:
    split = json.loads((folder / "manifest.json").read_text(encoding="utf8"))["split"]
    seen: dict[tuple[str, str], int] = defaultdict(int)
    jobs = []
    for row in read_csv(folder / "trials.csv.gz"):
        if (row["method"], row["arm"], row["captured"]) == ("UKF", "tuned_rms", "0"):
            seen[row["nominal"], row["start"]] += 1
            jobs.append((split, row, seen[row["nominal"], row["start"]] <= 2))
    if jobs:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            write_csv(folder / "diagnosis.csv", list(pool.map(diagnose_one, jobs)))


# Files.


def write_tables(folder: Path) -> None:
    for name, rows in reduce(folder).items():
        write_csv(folder / name, rows)


def differences(
    expected: Sequence[Row],
    actual: Sequence[Row],
    tolerance: float,
) -> list[str]:
    """Cells that differ, with numbers compared at a relative tolerance."""
    if len(expected) != len(actual):
        return [f"{len(expected)} rows expected, {len(actual)} found"]
    out = []
    for i, (left, right) in enumerate(zip(expected, actual, strict=True)):
        if left.keys() != right.keys():
            return ["The columns differ"]
        for name, a in left.items():
            b = str(fmt(right[name]))
            if a == b:
                continue
            try:
                close = math.isclose(
                    float(a),
                    float(b),
                    rel_tol=tolerance,
                    abs_tol=1e-6,
                )
            except ValueError:
                close = False
            if not close:
                out.append(f"row {i} {name}: {a} != {b}")
    return out


def input_warnings(folder: Path = EVIDENCE) -> list[str]:
    """Inputs whose exact bytes differ here. The last bit of a sine varies by platform."""
    out = []
    for row in known_rows()[:2]:
        v = inputs212(
            int(row["nominal"]),
            int(row["slope"]),
            row["noise"],
            int(row["seed"]),
        )[0]
        if hashlib.sha256(v.astype("<f8").tobytes()).hexdigest() != row["sha256"]:
            out.append(f"archived input {row['seed']}")
    stored = {
        (r["stratum"], r["block"], r["nominal"], r["noise"]): r["sha256"]
        for r in read_csv(folder / "inputs.csv.gz")
    }
    split = json.loads((folder / "manifest.json").read_text(encoding="utf8"))["split"]
    for stratum, nominal in CHECKED:
        v = signal(draw(split, stratum, 0), nominal, "snr40")
        digest = hashlib.sha256(v.astype("<f8").tobytes()).hexdigest()
        if digest != stored[str(stratum), "0", str(nominal), "snr40"]:
            out.append(f"input of stratum {stratum}, block 0, {nominal} Hz")
    return out


def check(folder: Path = EVIDENCE) -> list[str]:
    """Rebuild every table from the stored trials and repeat a few of the trials."""
    check_protocol()
    problems = []
    for name, rows in reduce(folder).items():
        found = differences(read_csv(folder / name), rows, 1e-6)
        problems += [f"{name}: {x}" for x in found]
    split = json.loads((folder / "manifest.json").read_text(encoding="utf8"))["split"]
    stored = read_csv(folder / "trials.csv.gz")
    for stratum, nominal in CHECKED:
        rows = one_input((split, stratum, 0, nominal, "snr40"))[0]
        key = (str(nominal), "snr40", str(stratum), "0")
        old = [
            r
            for r in stored
            if (r["nominal"], r["noise"], r["stratum"], r["block"]) == key
        ]
        problems += [f"trials {key}: {x}" for x in differences(old, rows, 1e-4)]
    again = [known_failure(row, exact=False) for row in known_rows()[:2]]
    again_text = [{k: str(fmt(v)) for k, v in row.items()} for row in again]
    drop = {"max_difference_hz"}  # Rounding of the platform.
    old = [
        {k: v for k, v in r.items() if k not in drop}
        for r in read_csv(folder / "known.csv")[:2]
    ]
    new = [{k: v for k, v in r.items() if k not in drop} for r in again_text]
    problems += [f"known.csv: {x}" for x in differences(old, new, 1e-4)]
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "step",
        nargs="?",
        choices=("known", "confirm", "tables", "diagnose"),
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--development",
        type=int,
        metavar="BLOCKS",
        help="use the test draws",
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        problems = check(args.output or EVIDENCE)
        for name in input_warnings(args.output or EVIDENCE):
            print(f"Warning: the bytes of the {name} differ from the stored hash")
        print("\n".join(problems) or "The tables match the stored trials.")
        return int(bool(problems))
    if args.step is None or args.output is None:
        parser.error("give a step and --output, or --check")
    if args.step == "known":
        known(args.output, args.workers)
    elif args.step == "confirm":
        split = DEVELOPMENT if args.development else CONFIRMATION
        confirm(args.output, split, args.development or BLOCKS, args.workers)
    elif args.step == "tables":
        write_tables(args.output)
    else:
        diagnose(args.output, args.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
