"""Prospective synthetic comparison of a Type-3 PLL and the unmodified PI baseline."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import inspect
import itertools
import json
from pathlib import Path
import platform

import numpy as np

from openfreqbench.experimental import ExperimentalRegistry

PROTOCOL = Path(__file__).resolve().parents[1] / "docs/next/protocols/type3_228.json"
PLAN = json.loads(PROTOCOL.read_bytes())
FS = PLAN["fs"]
EVENT = PLAN["event"]
RESTORE = PLAN["restore"]


def signal(nominal, case, seed):
    if nominal not in PLAN["nominal"] or case not in PLAN["cases"]:
        raise ValueError("Unexpected trial")
    t = np.arange(PLAN["samples"]) / FS
    u = np.maximum(0, t - EVENT / FS)
    phase = np.random.default_rng(seed).uniform(-np.pi, np.pi)
    base = nominal + {"minus2": -2, "plus2": 2}.get(case, 0)
    slope = {"down": -4, "up": 4}.get(case, 0)
    ref = base + slope * u
    theta = phase + 2 * np.pi * (base * t + 0.5 * slope * u * u)
    if case == "jump":
        theta[EVENT:] += np.pi / 4
        ref[EVENT] = np.nan
    v = np.sin(theta)
    if case == "sag":
        v[EVENT:RESTORE] *= 0.35
    if case == "dropout":
        v[EVENT:RESTORE] = 0
        ref[EVENT:RESTORE] = np.nan
    return t, v, ref


def score(ref, plain, type3, valid_plain, valid_type3, case):
    eligible = (np.arange(len(ref)) >= EVENT) & np.isfinite(ref)
    valid_plain = valid_plain & np.isfinite(plain)
    valid_type3 = valid_type3 & np.isfinite(type3)
    shared = eligible & valid_plain & valid_type3
    ok = int(shared.sum()) * 10 >= int(eligible.sum()) * 9
    out = dict(eligible=int(ok), coverage_shared=float(shared.sum() / eligible.sum()))
    settled = shared.copy()
    for name, values, valid in (
        ("plain", plain, valid_plain),
        ("type3", type3, valid_type3),
    ):
        error = values - ref
        out[f"coverage_{name}"] = float(valid[eligible].mean())
        out[f"rmse_{name}_hz"] = (
            float(np.sqrt(np.mean(error[shared] ** 2))) if ok else None
        )
        out[f"peak_{name}_hz"] = float(np.max(np.abs(error[shared]))) if ok else None
        out[f"dropout_{name}"] = (
            float(valid[EVENT:RESTORE].mean()) if case == "dropout" else None
        )
        settled &= np.abs(error) <= 0.1
    start = RESTORE if case in ("sag", "dropout") else EVENT
    counts = np.r_[0, np.cumsum(settled[start:])]
    windows = np.flatnonzero(counts[200:] - counts[:-200] == 200)
    out["joint_settling_ms"] = float(1000 * windows[0] / FS) if windows.size else None
    return out


def trial(job):
    nominal, case, seed, folder = job
    t, v, ref = signal(nominal, case, seed)
    original, new = (
        ExperimentalRegistry.build(m, {"fs": FS, "nominal_hz": nominal})
        for m in PLAN["methods"]
    )
    baseline = [
        original.update(float(x), float(ti)) for ti, x in zip(t, v, strict=True)
    ]
    plain = np.array([o.frequency_hz for o in baseline])
    valid_plain = np.array([o.valid for o in baseline])
    actual, type3, valid_type3 = new.update_many(v, t)
    np.testing.assert_array_equal(t, actual)
    if seed == PLAN["seeds"][0]:
        np.savez_compressed(
            folder / "traces" / f"{nominal}_{case}.npz",
            t=t,
            v=v,
            ref=ref,
            plain=plain,
            type3=type3,
            valid_plain=valid_plain,
            valid_type3=valid_type3,
        )
    return dict(
        nominal=nominal,
        case=case,
        seed=seed,
        sha256=hashlib.sha256(v.astype("<f8").tobytes()).hexdigest(),
        **score(ref, plain, type3, valid_plain, valid_type3, case),
    )


def summarize(group):
    ok = sum(row["eligible"] for row in group)
    result = dict(
        nominal=group[0]["nominal"],
        case=group[0]["case"],
        blocks=len(group),
        eligible=ok,
    )
    for field in (
        "coverage_plain",
        "coverage_type3",
        "coverage_shared",
        "rmse_plain_hz",
        "rmse_type3_hz",
        "peak_plain_hz",
        "peak_type3_hz",
        "dropout_plain",
        "dropout_type3",
        "joint_settling_ms",
    ):
        data = [row[field] for row in group if row[field] is not None]
        fn = np.max if field.startswith("peak") else np.mean
        if field == "joint_settling_ms":
            result["settled"] = len(data)
            fn = np.median
        withheld = field.startswith(("rmse", "peak")) and ok < 57
        result[field] = float(fn(data)) if data and not withheld else None
    return result


def save(path, rows):
    with path.open("x", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "traces").mkdir()
    low, high = PLAN["seeds"]
    cells = list(itertools.product(PLAN["nominal"], PLAN["cases"]))
    jobs = [(n, c, seed, folder) for n, c in cells for seed in range(low, high + 1)]
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(trial, jobs, chunksize=3))
    if len({row["sha256"] for row in rows}) != len(jobs):
        raise ValueError("Repeated signal in study")
    save(folder / "blocks.csv", rows)
    save(
        folder / "summary.csv",
        [
            summarize([r for r in rows if (r["nominal"], r["case"]) == cell])
            for cell in cells
        ],
    )
    sources = [PROTOCOL, Path(__file__)]
    for method in PLAN["methods"]:
        sources.append(Path(inspect.getfile(type(ExperimentalRegistry.build(method)))))
    manifest = dict(
        protocol=PLAN,
        python=platform.python_version(),
        numpy=np.__version__,
        sources={
            f.name: hashlib.sha256(f.read_text(encoding="utf8").encode()).hexdigest()
            for f in sources
        },
        rows=hashlib.sha256((folder / "blocks.csv").read_bytes()).hexdigest(),
    )
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run(args.study, args.workers)
