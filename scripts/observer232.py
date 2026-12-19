"""Repeated paired overhead diagnostics for the unchanged compute-model CI workload."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys

import numpy as np
import psutil
from scripts.benchmark_compute_model import _run
from threadpoolctl import threadpool_info

STARTS = 9
REPETITIONS = 8
FRAMES = 320
LIMIT = 0.05
THREADS = (
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OMP_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)


def one_process():
    import time

    x = np.random.default_rng(812).normal(size=(FRAMES, 8, 4096))
    timestamps = [i / 1000 for i in range(FRAMES)]
    for enabled in (False, True):
        if _run(x, timestamps, enabled) != FRAMES:
            raise RuntimeError("Warm-up changed the workload")
    pools = [
        dict(library=p["internal_api"], threads=p["num_threads"], version=p["version"])
        for p in threadpool_info()
        if p["user_api"] == "blas"
    ]
    if not pools or any(p["threads"] != 1 for p in pools):
        raise RuntimeError("Expected one BLAS thread")
    pairs = []
    psutil.cpu_percent()
    process = psutil.Process()
    for i in range(REPETITIONS):
        pair = {"order": "BA" if i % 2 else "AB"}
        for enabled in (True, False) if i % 2 else (False, True):
            start = time.perf_counter_ns()
            n = _run(x, timestamps, enabled)
            elapsed = time.perf_counter_ns() - start
            if n != FRAMES:
                raise RuntimeError("Unexpected delivered count")
            pair["model" if enabled else "baseline"] = elapsed
        pairs.append(pair)
    return dict(
        cpu_percent=psutil.cpu_percent(),
        tables=pools,
        pairs_ns=pairs,
        rss_after=process.memory_info().rss,
    )


def summarize(rows):
    if len(rows) != STARTS:
        raise ValueError("Expected all independent process starts")
    paired = []
    ratios = []
    cluster_medians = []
    for row in rows:
        values = row["pairs_ns"]
        if len(values) != REPETITIONS:
            raise ValueError("Incomplete repetition list")
        base = []
        model = []
        for index, pair in enumerate(values):
            if pair["order"] != ("BA" if index % 2 else "AB"):
                raise ValueError("Unbalanced schedule")
            if any(
                type(pair[k]) is not int or pair[k] <= 0 for k in ("baseline", "model")
            ):
                raise ValueError("Invalid timing")
            base.append(pair["baseline"])
            model.append(pair["model"])
        d = [(b - a) / a for a, b in zip(base, model, strict=True)]
        ratios.append(
            (statistics.median(model) - statistics.median(base))
            / statistics.median(base),
        )
        cluster_medians.append(statistics.median(d))
        paired.extend(d)

    def interval(data):
        boot = np.random.default_rng(232050).choice(data, size=(10000, STARTS))
        return np.percentile(np.median(boot, axis=1), [2.5, 97.5]).tolist()

    return dict(
        threshold_fraction=LIMIT,
        ci_style_ratio_by_start=ratios,
        ci_style_exceedances=sum(r > LIMIT for r in ratios),
        median_ci_style_fraction=statistics.median(ratios),
        median_ci_style_interval=interval(ratios),
        paired_median_by_start=cluster_medians,
        median_of_paired_medians=statistics.median(cluster_medians),
        paired_median_interval=interval(cluster_medians),
        pooled_descriptive_min_median_max=[
            min(paired),
            statistics.median(paired),
            max(paired),
        ],
        baseline_first_median=statistics.median(paired[::2]),
        model_first_median=statistics.median(paired[1::2]),
    )


def run(path):
    if path.exists():
        raise FileExistsError(path)
    rows = []
    for _ in range(STARTS):
        raw = subprocess.check_output(
            [sys.executable, "-m", "scripts.observer232", "--child"],
            env={**os.environ, **dict.fromkeys(THREADS, "1")},
        )
        rows.append(json.loads(raw))
    payload = dict(
        schema="observer232-v1",
        os=platform.system(),
        cpu=platform.processor(),
        cpus=os.cpu_count(),
        python=platform.python_version(),
        numpy=np.__version__,
        input_shape=[FRAMES, 8, 4096],
        dtype="float64",
        seed=812,
        timing="perf_counter_ns",
        warmup="One AB pair per fresh interpreter excluded",
        summary=summarize(rows),
        starts=rows,
    )
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps(payload["summary"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--child", action="store_true")
    group.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(one_process()))
    else:
        run(args.output)
