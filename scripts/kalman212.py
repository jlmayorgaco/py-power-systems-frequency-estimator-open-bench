"""Preregistered paired calibration of the three shipped two-state Kalman filters."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import time

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "docs/next/protocols/kalman212.json"
LOCK = "c0b6f819b07ab588eff5e8cc34b596b0b09bd52a69c864e15d1a6c928b6a200b"
CFG = json.loads(PROFILE.read_bytes())
METHODS = CFG["methods"]
ARMS = CFG["arms"]
N = 5000
FS = 10000
POST = slice(2000, N)
PRE = slice(1000, 2000)
TIME = np.arange(N) / FS
GRID = list(itertools.product(CFG["q"], CFG["r"]))
DEFAULT = (1.0, 0.01)
CONDITIONS = list(itertools.product(CFG["nominal"], CFG["slope"], CFG["noise"]))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity():
    if digest(PROFILE.read_text(encoding="utf8").encode()) != LOCK:
        raise ValueError("Registration changed")
    base = ROOT / "src/openfreqbench/estimators"
    paths = [
        base / "registry.py",
        base / "common/base.py",
        *[
            base / "monophasic/f1_kalman" / file
            for file in ("ckf.py", "ukf.py", "ekf_freq.py", "_sigma.py")
        ],
    ]
    return {
        "protocol": LOCK,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "sources": {
            p.name: digest(p.read_text(encoding="utf8").encode())
            for p in [*paths, Path(__file__)]
        },
    }


def seeds(stage):
    a, b = CFG[stage]
    return range(a, b + 1)


def inputs(nominal, slope, noise, seed):
    rng = np.random.default_rng(seed)
    phase = rng.uniform(-np.pi, np.pi)
    peak = rng.uniform(0.65, 1.25)
    z = rng.standard_normal(N)
    u = np.maximum(TIME - 0.2, 0)
    truth = nominal - 0.5 + slope * u
    v = peak * np.sin(phase + 2 * np.pi * ((nominal - 0.5) * TIME + 0.5 * slope * u**2))
    if noise == "snr40":
        v += (peak / np.sqrt(2) / 100) * z
    elif noise != "clean":
        raise ValueError("Unknown noise exposure")
    return v, truth, peak


def rms_amplitude(voltage, nominal):
    """Peak amplitude at n uses [n-L,n), including no samples from n."""
    length = round(FS / nominal)
    out = np.ones(len(voltage))
    if len(out) > length:
        energy = np.r_[0.0, np.cumsum(voltage[:-1] ** 2)]
        out[length:] = np.sqrt(
            np.maximum(1e-6, 2 * (energy[length:] - energy[:-length]) / length),
        )
    return out


def predict(method, q, r, v, amplitude):
    est = EstimatorRegistry.build(method, {"fs": float(FS), "q_omega": q, "r": r})
    y = np.full(len(v), np.nan)
    used = np.full(len(v), np.nan)
    failure = ""
    # Study-only intervention. No reference or future value reaches update.
    for i, sample in enumerate(v):
        if amplitude is not None:
            est._A = float(amplitude[i])
        used[i] = est._A
        try:
            result = est.update(float(sample), i / FS)
        except (ArithmeticError, ValueError, np.linalg.LinAlgError) as exc:
            failure = type(exc).__name__
            break
        if not np.isfinite(result.frequency_hz):
            failure = "nonfinite estimate"
        elif result.valid:
            y[i] = result.frequency_hz
    return y, used, failure


def first_settled(post_errors):
    ok = np.abs(post_errors) <= 0.1
    edges = np.diff(np.r_[0, ok.astype(int), 0])
    starts = np.flatnonzero(edges == 1)
    lengths = np.flatnonzero(edges == -1) - starts
    indices = starts[lengths >= 200]
    return float(indices[0]) / 10 if len(indices) else None


def measure(y, amp, truth, peak, failure):
    error = y - truth
    post = error[POST]
    valid = post[np.isfinite(post)]
    before = error[PRE]
    before = before[np.isfinite(before)]
    index = np.flatnonzero(np.isfinite(y))
    a = amp[PRE]
    n = len(valid)
    return dict(
        status="error" if failure else ("ok" if n >= 2850 else "invalid"),
        first=int(index[0]) if len(index) else None,
        valid=n,
        coverage=n / 3000,
        rmse_hz=float(np.sqrt(np.mean(valid**2))) if n else None,
        peak_hz=float(np.max(np.abs(valid))) if n else None,
        settling_ms=first_settled(post),
        amp_bias_pu=float(a.mean() - peak) if np.isfinite(a).all() else None,
        amp_ripple_pu=float(a.std()) if np.isfinite(a).all() else None,
        frequency_ripple_hz=float(before.std()) if len(before) else None,
        loss_hz=float(np.sqrt(((valid**2).sum() + 1600 * (3000 - n)) / 3000)),
        failure=failure,
    )


def one_block(job):
    folder, condition, seed, chosen = job
    nominal, slope, noise = condition
    v, truth, peak = inputs(*condition, seed)
    common = dict(
        nominal=nominal,
        slope=slope,
        noise=noise,
        seed=seed,
        sha256=digest(v.astype("<f8").tobytes()),
    )
    causal = rms_amplitude(v, nominal)
    rows = []
    shape = (len(METHODS), len(ARMS))
    frequency = np.full((*shape, N), np.nan)
    amplitude = np.full_like(frequency, np.nan)
    errors = np.zeros(shape, dtype=bool)
    for m, method in enumerate(METHODS):
        if chosen is None:
            variants = [("rms", q, r) for q, r in GRID]
        else:
            tuned = (chosen[method]["q"], chosen[method]["r"])
            variants = [
                (arm, *(tuned if arm.startswith("tuned") else DEFAULT)) for arm in ARMS
            ]
        cache = {}
        for i, (arm, q, r) in enumerate(variants):
            key = (q, r, arm.endswith("rms"))
            if key not in cache:
                cache[key] = predict(method, q, r, v, causal if key[-1] else None)
            y, a, failure = cache[key]
            rows.append(
                dict(
                    **common,
                    method=method,
                    arm=arm,
                    q=q,
                    r=r,
                    **measure(y, a, truth, peak, failure),
                ),
            )
            if chosen is not None:
                frequency[m, i] = y
                amplitude[m, i] = a
                errors[m, i] = bool(failure)
    if chosen is not None:
        path = folder / "traces" / f"{nominal}_{slope}_{noise}_{seed}.npz"
        with path.open("xb") as file:
            np.savez_compressed(
                file,
                voltage=v,
                reference=truth,
                frequency=frequency,
                amplitude=amplitude,
                errors=errors,
            )
    return rows


def select(rows):
    history = {}
    for row in rows:
        k = (row["method"], float(row["q"]), float(row["r"]))
        block = (int(row["nominal"]), int(row["slope"]), row["noise"], int(row["seed"]))
        loss = float(row["loss_hz"])
        if (
            row["arm"] != "rms"
            or not np.isfinite(loss)
            or loss < 0
            or block in history.setdefault(k, {})
        ):
            raise ValueError("Invalid or duplicate tuning record")
        history[k][block] = loss
    blocks = {(*c, s) for c in CONDITIONS for s in seeds("calibration")}
    if set(history) != {(m, *pair) for m in METHODS for pair in GRID} or any(
        set(d) != blocks for d in history.values()
    ):
        raise ValueError("Incomplete or contaminated tuning split")
    output = {}
    for m in METHODS:
        _, q, r = min((np.mean(list(history[m, q, r].values())), q, r) for q, r in GRID)
        output[m] = dict(q=q, r=r)
    return output


def save_json(file, data):
    with file.open("x", encoding="utf8") as f:
        json.dump(data, f, allow_nan=False, indent=2, sort_keys=True)
        f.write("\n")


def read_csv(file):
    with file.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def run(folder, workers, stage):
    provenance = identity()
    if stage == "calibration":
        folder.mkdir(parents=True, exist_ok=False)
        chosen = None
    else:
        manifest = json.loads((folder / "calibration.json").read_bytes())
        if manifest["identity"] != provenance or manifest["digest"] != digest(
            (folder / "calibration.csv").read_bytes(),
        ):
            raise ValueError("Calibration or implementation changed")
        chosen = select(read_csv(folder / "calibration.csv"))
        if chosen != json.loads((folder / "selected.json").read_bytes()):
            raise ValueError("Unexpected selection")
        (folder / "traces").mkdir()
    start = time.perf_counter()
    jobs = [(folder, c, s, chosen) for c in CONDITIONS for s in seeds(stage)]
    path = folder / ("calibration.csv" if chosen is None else "results.csv")
    seen = set()
    for name in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[name] = "1"
    with (
        path.open("x", encoding="utf8", newline="") as f,
        ProcessPoolExecutor(max_workers=workers) as pool,
    ):
        for i, rows in enumerate(pool.map(one_block, jobs), 1):
            if i == 1:
                writer = csv.DictWriter(
                    f,
                    fieldnames=list(rows[0]),
                    lineterminator="\n",
                )
                writer.writeheader()
            key = rows[0]["sha256"]
            if key in seen:
                raise ValueError("Repeated input")
            seen.add(key)
            writer.writerows(rows)
            f.flush()
            if i % 8 == 0 or i == 1:
                print(
                    f"{stage} {i}/{len(jobs)} {time.perf_counter()-start:.1f} s",
                    flush=True,
                )
    if chosen is None:
        save_json(folder / "selected.json", select(read_csv(path)))
    save_json(
        folder / (stage + ".json"),
        dict(
            identity=provenance,
            digest=digest(path.read_bytes()),
            workers=workers,
            seconds=time.perf_counter() - start,
            blocks=len(jobs),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("calibration", "validation"))
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.workers < 1 or args.workers > 61:
        parser.error("Expected 1 to 61 workers")
    run(args.study, args.workers, args.stage)
