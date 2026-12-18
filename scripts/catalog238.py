"""Frozen first-event qualification of the registry, separate from paired-209-v1."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.matrix import (
    DEFAULT_WEIGHTS,
    PLAYBACK,
    Task,
    _observations,
    _predict,
)
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)
from openfreqbench.estimators.registry import EstimatorRegistry as Methods
from openfreqbench.scenarios.matrix import build_case
from openfreqbench.scenarios.registry import ScenarioRegistry as Cases

REV = "59527f2192523819c51e9b20ed6a09cf2d18c5f6"
BASE = 238500
BLOCKS = 60
EXTRAS = ["TKEOBackwardV1", "ZeroCrossing.measured-v1"]
WINDOWS = {
    "pre": (2800, 3000),
    "onset": (3001, 3201),
    "early": (3201, 4001),
    "middle": (4001, 6001),
    "late": (6001, 8001),
    "post": (3001, 8001),
}
LIMITS = {"short": 200, "long": 800}
ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "docs/next/protocols/catalog238.json"


def encode(x):
    return json.dumps(
        x,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint():
    base = ROOT / "src/openfreqbench"
    paths = [
        p
        for module in ("estimators", "scenarios")
        for p in (base / module).rglob("*.py")
    ]
    paths.append(base / "application/matrix.py")
    return sha(
        encode(
            {
                p.relative_to(base).as_posix(): sha(
                    p.read_text(encoding="utf8").encode(),
                )
                for p in paths
            },
        ),
    )


def classify(name, case):
    if name == "Baseline_Passthrough":
        return "negative-control"
    if name == "PI_GRU":
        return "unavailable-training-split"
    if case["reference_kind"] != "analytic":
        return "no-independent-reference"
    if name == "TKEOBackwardV1" and case["nominal"] != 60:
        return "incompatible-nominal"
    if name not in EXTRAS and Methods.get(name).SPEC.is_three_phase:
        return "incompatible-channels"
    return "attempt"


def snapshot():
    methods = {
        n: dict(
            spec=Methods.get(n).descriptor(),
            defaults=Methods.get(n).default_config(),
        )
        for n in Methods.list_names()
    }
    cases = {}
    for name in Cases.list_names():
        a = build_case(name, 2381)
        b = build_case(name, 2382)
        onset = (a.schema["event_times_s"] or [0.3])[0]
        start = round(onset * a.state.fs_hz) - 3000
        if name != PLAYBACK and (
            start < 0 or start + 8000 > len(a.t) or a.state.fs_hz != 10000
        ):
            raise ValueError(name)
        cases[name] = dict(
            descriptor=a.schema,
            first=start,
            nominal=float(a.state.f_nom_hz),
            reference_kind=a.schema["reference_kind"],
            access=a.schema["observation"],
            domain=a.schema["input_kind"],
            stochastic=not np.array_equal(a.v[:, 0], b.v[:, 0]),
            stratum="calibration" if name in Cases.list_tuning_names() else "test",
        )
    if len(methods) != 40 or len(cases) != 28:
        raise ValueError("Registry snapshot drift")
    return dict(
        schema="catalog238-v1",
        revision=REV,
        registry_sha256=fingerprint(),
        methods=methods,
        scenarios=cases,
        variants=EXTRAS,
        seed=BASE,
        blocks=BLOCKS,
        windows=WINDOWS,
        latency_samples=LIMITS,
        fs=10000,
        minimum_pair_fraction=0.95,
        policy="first event or t=0.3 s, phase A, reset at -300 ms, no shift; anchor ZeroCrossing; use available end at 499.9 ms if final sample absent",
        exclusions=["PI_GRU unknown training split", "playback missing reference"],
        variant_configs={
            "TKEOBackwardV1": "252-v1",
            "ZeroCrossing.measured-v1": "253-v1",
        },
        inference="exploratory, 50 Hz generalization separated, no ranking across strata",
    )


def table(path, rows):
    with path.open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def classify_all(profile):
    return [
        dict(
            scenario=n,
            method=m,
            status=classify(m, c),
            domain=c["domain"],
            access=c["access"],
            nominal=c["nominal"],
            stratum=c["stratum"],
            planned=(
                (BLOCKS if c["stochastic"] else 1)
                if classify(m, c) in ("attempt", "negative-control") and n != PLAYBACK
                else 0
            ),
        )
        for n, c in profile["scenarios"].items()
        for m in profile["methods"]
    ]


def evaluate(name, t, v, nominal):
    if name == EXTRAS[0]:
        hz, valid, _ = TKEOBackwardV1().process_block(v)
        return np.where(valid, hz, np.nan), 3, None
    if name == EXTRAS[1]:
        z = ZeroCrossingEstimator({"validity_policy": "measured-v1"})
        hz = np.empty(len(t))
        for i, x in enumerate(v):
            e = z.update(float(x), float(t[i]))
            hz[i] = e.frequency_hz if e.valid else np.nan
        return hz, z.structural_latency_samples(), None
    meta, y = _predict(name, t, v, 10000.0, nominal, DEFAULT_WEIGHTS)
    return y, meta["latency_samples"], meta["reason"]


def run_case(job):
    name, case, methods, block, destination, identity = job
    path = destination / f"{name}-{block:02}.npz"
    if path.exists() and path.with_suffix(".sha256").exists():
        if sha(path.read_bytes()) != path.with_suffix(".sha256").read_text():
            raise ValueError(f"Corrupt checkpoint {path}")
        with np.load(path, allow_pickle=False) as data:
            if (
                str(data["identity"]) != identity
                or str(data["scenario"]) != name
                or int(data["block"]) != block
            ):
                raise ValueError("Incompatible checkpoint")
            return str(data["input_id"])
    seed = BASE + block
    _, t, v, ref = _observations(Task(name, seed, [], None, DEFAULT_WEIGHTS))
    segment = slice(case["first"], case["first"] + 8001)
    t, v, ref = (np.ascontiguousarray(a[segment], dtype="<f8") for a in (t, v, ref))
    if (
        len(v) not in (8000, 8001)
        or not np.all(np.isfinite(v))
        or not np.allclose(np.diff(t), 0.0001, rtol=0, atol=1e-12)
    ):
        raise ValueError("Unexpected time grid")
    key = sha(t.tobytes() + v.tobytes())
    v.setflags(write=False)
    t.setflags(write=False)
    records = []
    hz = np.full((len(methods), len(v)), np.nan)
    with threadpool_limits(limits=1):
        for i, method in enumerate(methods):
            reason = classify(method, case)
            latency = None
            start = perf_counter()
            if reason in ("attempt", "negative-control"):
                try:
                    hz[i], latency, error = evaluate(method, t, v, case["nominal"])
                    if error:
                        reason = error
                    elif reason == "attempt":
                        reason = "ok"
                except Exception as exc:
                    reason = f"failed:{type(exc).__name__}"
            records.append(
                dict(
                    name=method,
                    status=reason,
                    latency=latency,
                    cost=perf_counter() - start,
                ),
            )
    tmp = path.with_suffix(".part")
    with tmp.open("wb") as f:
        np.savez_compressed(
            f,
            scenario=name,
            block=block,
            identity=identity,
            input_id=key,
            time=t,
            voltage=v,
            reference=ref,
            hz=hz,
            methods=encode(records).decode(),
        )
    os.replace(tmp, path)
    path.with_suffix(".sha256").write_text(sha(path.read_bytes()), encoding="ascii")
    return key


def run(profile, out, workers):
    if encode(profile) != encode(snapshot()):
        raise ValueError("Frozen catalog drift")
    identity = sha(encode(profile) + Path(__file__).read_text(encoding="utf8").encode())
    folder = out / "traces"
    folder.mkdir(parents=True, exist_ok=True)
    rows = classify_all(profile)
    classification = out / "classification.csv"
    if not classification.exists():
        table(classification, rows)
    methods = sorted(profile["methods"]) + EXTRAS
    jobs = [
        (name, c, methods, i, folder, identity)
        for i in range(BLOCKS)
        for name, c in sorted(profile["scenarios"].items())
        if name != PLAYBACK and (i == 0 or c["stochastic"])
    ]
    print("records", len(jobs), "workers", workers, "identity", identity, flush=True)
    keys = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(run_case, j): j for j in jobs}
        for k, f in enumerate(as_completed(pending), 1):
            job = pending[f]
            key = f.result()
            seen = keys.setdefault(job[0], set())
            if key in seen:
                raise ValueError(f"Duplicate stochastic draw {job[0]}")
            seen.add(key)
            if k % 10 == 0:
                print(k, len(jobs), flush=True)
    (out / "complete.json").write_bytes(
        encode(dict(identity=identity, records=len(jobs))),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["freeze", "run"])
    p.add_argument("--profile", type=Path, default=DEFAULT)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.mode == "freeze":
        frozen = snapshot()
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "catalog238.json").write_bytes(encode(frozen) + b"\n")
        table(args.output / "classification.csv", classify_all(frozen))
    else:
        run(json.loads(args.profile.read_bytes()), args.output, args.workers)
