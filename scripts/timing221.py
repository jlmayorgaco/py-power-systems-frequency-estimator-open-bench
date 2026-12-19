"""Prospective paired streaming timing experiment for issue 221."""

from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import statistics
import sys
import time

CONFIG = {
    "schema": "timing221-v1",
    "fs_hz": 1000,
    "samples": 400,
    "report_stride": 10,
    "score_start": 50,
    "delay_samples": 20,
    "budgets_ms": [20, 40, 80],
    "methods": ["crossing", "held", "delayed"],
    "exploratory_seed": 1000,
    "exploratory_trials": 3,
    "confirmatory_seed": 50000,
    "confirmatory_trials": 60,
    "coverage_min": 0.95,
    "signal": "f=60+4*sin(2*pi*3*t+phase)+3*t Hz; Gaussian voltage noise sigma=0.002",
    "timing": "physical time is midpoint of last two rising crossings; emit on 10-sample grid",
    "cost": "perf_counter_ns around initialization and complete streaming loop separately",
    "endpoint": "paired trial RMSE against truth at report emission grid; age since physical time",
    "failure": "withhold pair if shared eligible grid coverage below 0.95 in any trial",
}


def encode(value):
    return (
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source_hash():
    return sha(Path(__file__).read_bytes())


def signal(seed):
    rng = random.Random(seed)
    phase = rng.uniform(-math.pi, math.pi)
    omega = 2 * math.pi * 3
    values, truth = [], []
    for i in range(CONFIG["samples"]):
        t = i / CONFIG["fs_hz"]
        f = 60 + 4 * math.sin(omega * t + phase) + 3 * t
        cycles = (
            60 * t
            + 4 * (math.cos(phase) - math.cos(omega * t + phase)) / omega
            + 1.5 * t * t
        )
        values.append(math.sin(2 * math.pi * cycles) + rng.gauss(0, 0.002))
        truth.append(f)
    return values, truth


class Crossing:
    def __init__(self, method):
        if method not in CONFIG["methods"]:
            raise ValueError("Unknown method")
        self.method = method
        self.previous = None
        self.cross = None
        self.pending = deque()
        self.held = False

    def update(self, i, value):
        if self.previous is not None and self.previous <= 0 < value:
            cross = i - 1 + (-self.previous) / (value - self.previous)
            if self.cross is not None:
                self.latest = (self.cross + cross, cross - self.cross)
            self.cross = cross
        self.previous = value
        if i % CONFIG["report_stride"]:
            return None
        latest = getattr(self, "latest", None)
        if latest is not None and (self.method != "held" or not self.held):
            twice_mid, period = latest
            delay = CONFIG["delay_samples"] if self.method == "delayed" else 0
            self.pending.append((i + delay, twice_mid / 2, CONFIG["fs_hz"] / period))
            self.held = True
        emitted = None
        while self.pending and self.pending[0][0] <= i:
            _, physical, estimate = self.pending.popleft()
            emitted = (physical, estimate, i)
        return emitted


def stream(values, method):
    start = time.perf_counter_ns()
    estimator = Crossing(method)
    init_ns = time.perf_counter_ns() - start
    records = []
    start = time.perf_counter_ns()
    for i, value in enumerate(values):
        record = estimator.update(i, value)
        if record is not None:
            records.append(record)
    wall_ns = time.perf_counter_ns() - start
    return records, init_ns, wall_ns


def grid(records):
    out = {}
    j = 0
    latest = None
    for i in range(CONFIG["score_start"], CONFIG["samples"], CONFIG["report_stride"]):
        while j < len(records) and records[j][2] <= i:
            latest = records[j]
            j += 1
        if latest is not None:
            physical, estimate, emitted = latest
            if not (
                math.isfinite(physical)
                and math.isfinite(estimate)
                and physical <= emitted <= i
            ):
                raise ValueError("Invalid or retrospectively shifted timestamp")
            out[i] = (physical, estimate, emitted)
    return out


def compare(trials):
    rows = []
    for budget in CONFIG["budgets_ms"]:
        for a, b in [("crossing", "held"), ("crossing", "delayed")]:
            gaps, coverage = [], []
            for trial in trials:
                grids = trial["grids"]
                eligible = []
                total = len(
                    range(
                        CONFIG["score_start"],
                        CONFIG["samples"],
                        CONFIG["report_stride"],
                    ),
                )
                for i in sorted(set(grids[a]) & set(grids[b])):
                    if all(
                        (i - grids[m][i][0]) * 1000 / CONFIG["fs_hz"] <= budget
                        for m in (a, b)
                    ):
                        eligible.append(i)
                coverage.append(len(eligible) / total)
                if eligible:
                    rms = [
                        math.sqrt(
                            statistics.mean(
                                (grids[m][i][1] - trial["truth"][i]) ** 2
                                for i in eligible
                            ),
                        )
                        for m in (a, b)
                    ]
                    gaps.append(rms[0] - rms[1])
            supported = (
                bool(coverage)
                and min(coverage) >= CONFIG["coverage_min"]
                and len(gaps) == len(trials)
            )
            rows.append(
                dict(
                    budget_ms=budget,
                    a=a,
                    b=b,
                    status="ok" if supported else "unsupported",
                    min_coverage=min(coverage) if coverage else 0,
                    paired_rmse_difference_hz=(
                        statistics.mean(gaps) if supported else None
                    ),
                ),
            )
    return rows


def run(seed, count):
    seen, trials, evidence, failures = set(), [], [], []
    for s in range(seed, seed + count):
        values, truth = signal(s)
        identity = sha(encode(values))
        if identity in seen:
            raise ValueError("Repeated input")
        seen.add(identity)
        grids = {}
        methods = {}
        for method in CONFIG["methods"]:
            try:
                records, init_ns, wall_ns = stream(values, method)
                grids[method] = grid(records)
                methods[method] = dict(
                    records=records,
                    init_ns=init_ns,
                    wall_ns=wall_ns,
                )
            except Exception as exc:
                failures.append(dict(seed=s, method=method, error=type(exc).__name__))
                grids[method] = {}
        trials.append(dict(grids=grids, truth=truth))
        evidence.append(dict(seed=s, signal_sha256=identity, methods=methods))
    return dict(
        schema=CONFIG["schema"],
        config=CONFIG,
        source_sha256=source_hash(),
        environment=dict(python=sys.version, platform=platform.platform()),
        seed=seed,
        count=count,
        failures=failures,
        comparisons=compare(trials),
        evidence=evidence,
    )


def make_lock():
    return dict(config=CONFIG, source_sha256=source_hash(), status="prospective")


def validate_lock(lock, expected):
    if sha(encode(lock)) != expected or lock != make_lock():
        raise ValueError("Lock digest, source or configuration mismatch")


def check_split(exploratory, confirmatory):
    a = {r["signal_sha256"] for r in exploratory["evidence"]}
    b = {r["signal_sha256"] for r in confirmatory["evidence"]}
    sa = {r["seed"] for r in exploratory["evidence"]}
    sb = {r["seed"] for r in confirmatory["evidence"]}
    if (
        len(a) != exploratory["count"]
        or len(b) != confirmatory["count"]
        or a & b
        or sa & sb
    ):
        raise ValueError("Repeated inputs or seeds across splits")


def verify_evidence(result):
    """Rebuild deterministic inputs, outputs and comparisons without using wall times."""
    if result["source_sha256"] != source_hash() or result["config"] != CONFIG:
        raise ValueError("Evidence configuration or source drift")
    if result["count"] != len(result["evidence"]):
        raise ValueError("Incomplete evidence")
    trials = []
    observed_failures = []
    for offset, row in enumerate(result["evidence"]):
        seed = result["seed"] + offset
        if row["seed"] != seed:
            raise ValueError("Unexpected seed")
        values, truth = signal(seed)
        if sha(encode(values)) != row["signal_sha256"]:
            raise ValueError("Input identity mismatch")
        grids = {}
        for method in CONFIG["methods"]:
            if method not in row["methods"]:
                observed_failures.append((seed, method))
                grids[method] = {}
                continue
            record = row["methods"][method]
            expected, _, _ = stream(values, method)
            # JSON round trips tuples into lists.
            if encode(expected) != encode(record["records"]):
                raise ValueError("Prediction or emission timing mismatch")
            if record["init_ns"] < 0 or record["wall_ns"] < 0:
                raise ValueError("Invalid wall duration")
            grids[method] = grid(record["records"])
        trials.append(dict(grids=grids, truth=truth))
    reported = [(f["seed"], f["method"]) for f in result["failures"]]
    if reported != observed_failures or compare(trials) != result["comparisons"]:
        raise ValueError("Unreported failure or comparison mismatch")


def check_prospective_inputs(exploratory):
    seen = {r["signal_sha256"] for r in exploratory["evidence"]}
    for seed in range(
        CONFIG["confirmatory_seed"],
        CONFIG["confirmatory_seed"] + CONFIG["confirmatory_trials"],
    ):
        identity = sha(encode(signal(seed)[0]))
        if identity in seen:
            raise ValueError("Repeated input across splits")
        seen.add(identity)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["explore", "lock", "confirm", "verify"])
    parser.add_argument("output", type=Path)
    parser.add_argument("--lock", type=Path)
    parser.add_argument("--lock-sha256")
    parser.add_argument("--exploratory", type=Path)
    args = parser.parse_args()
    if args.action == "verify":
        result = json.loads(args.output.read_text(encoding="utf-8"))
        verify_evidence(result)
        print("Evidence verified")
        return
    if args.action == "lock":
        result = make_lock()
    elif args.action == "explore":
        result = run(CONFIG["exploratory_seed"], CONFIG["exploratory_trials"])
    else:
        if not args.lock or not args.lock_sha256 or not args.exploratory:
            parser.error("confirm requires --lock, --lock-sha256 and --exploratory")
        lock = json.loads(args.lock.read_text(encoding="utf-8"))
        validate_lock(lock, args.lock_sha256)
        exploratory = json.loads(args.exploratory.read_text(encoding="utf-8"))
        if (
            exploratory["source_sha256"] != source_hash()
            or exploratory["config"] != CONFIG
        ):
            raise ValueError("Exploratory configuration drift")
        if (
            exploratory["seed"] != CONFIG["exploratory_seed"]
            or exploratory["count"] != CONFIG["exploratory_trials"]
        ):
            raise ValueError("Unexpected exploratory split")
        verify_evidence(exploratory)
        check_prospective_inputs(exploratory)
        result = run(CONFIG["confirmatory_seed"], CONFIG["confirmatory_trials"])
        check_split(exploratory, result)
        result["lock_sha256"] = args.lock_sha256
        result["exploratory_sha256"] = sha(args.exploratory.read_bytes())
    with args.output.open("xb") as stream_out:
        stream_out.write(encode(result))
    print(sha(encode(result)))
    if result.get("failures"):
        raise SystemExit(3)


if __name__ == "__main__":
    main()
