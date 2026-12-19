"""Supplement #232 with aligned P03 Koopman prefix/continuation timings."""

# ruff: noqa: E402  # Limit native threads before importing numerical libraries.

from __future__ import annotations

import os

for key in (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[key] = "1"

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import suppress
from copy import deepcopy
import csv
import hashlib
import importlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import statistics
import sys
from tempfile import TemporaryDirectory
import time

import numpy as np
import psutil
from threadpoolctl import threadpool_info, threadpool_limits

from openfreqbench.application.panel_protocol import MODULES, checkpoint_id, fingerprint
from openfreqbench.io.panel import read_plan, read_record, read_runtime
from openfreqbench.runners import panel

METHOD = "koopman"
INDEX = MODULES.index(METHOD)
REPS = 5


def initialize(folder, spec):
    global MODEL, PARAMS
    sys.path.insert(0, folder)
    threadpool_limits(limits=1)
    module = importlib.import_module("estimators." + METHOD)
    if Path(module.__file__).resolve().parent != Path(folder) / "estimators":
        raise ValueError("Unexpected P03 module")
    MODEL = getattr(module, spec["estimator_class"])
    PARAMS = spec["defaults"]


def run_block(job):
    folder, identity, block = job
    try:
        start = time.perf_counter()
        record = read_record(Path(folder), "F34", block, identity)
        read_s = time.perf_counter() - start
        t, v = record.time, record.voltage
        start = time.perf_counter()
        model = MODEL(**PARAMS)
        prefix = np.asarray(model.estimate(t[:3000].copy(), v[:3000].copy()))
        prefix_s = time.perf_counter() - start

        def continuation():
            return np.concatenate(
                (prefix, np.asarray(deepcopy(model).step_vectorized(v[3000:].copy()))),
            )

        # One untimed warm continuation establishes parity with the frozen campaign.
        prediction = continuation()
        expected = record.predictions[INDEX]
        if prediction.shape != expected.shape or not np.array_equal(
            np.isfinite(prediction),
            np.isfinite(expected),
        ):
            raise ValueError("Prediction shape or mask mismatch")
        finite = np.isfinite(expected)
        if not finite.any() or not np.allclose(
            prediction[finite],
            expected[finite],
            atol=1e-8,
            rtol=1e-10,
        ):
            raise ValueError("Prediction values differ from campaign")
        error = float(np.max(np.abs(prediction[finite] - expected[finite])))
        timings = []
        for _rep in range(REPS):
            start = time.perf_counter()
            result = continuation()
            elapsed = time.perf_counter() - start
            np.testing.assert_allclose(
                result,
                prediction,
                atol=0,
                rtol=0,
                equal_nan=True,
            )
            timings.append(elapsed)
        return dict(
            block=block,
            status="ok",
            input_sha256=record.input_sha256,
            read_s=read_s,
            prefix_s=prefix_s,
            continuation_s=timings,
            max_error_hz=error,
            pid=os.getpid(),
        )
    except Exception as exc:
        return dict(
            block=block,
            status="failed",
            error=type(exc).__name__ + ": " + str(exc),
            pid=os.getpid(),
        )


def tree_rss():
    total = 0
    try:
        proc = psutil.Process()
        children = [proc, *proc.children(recursive=True)]
        for child in children:
            with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                total += child.memory_info().rss
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return total


def machine_card():
    return dict(
        packages={
            name: version(name)
            for name in (
                "numpy",
                "scipy",
                "numba",
                "llvmlite",
                "threadpoolctl",
                "psutil",
            )
        },
        libraries=threadpool_info(),
        numpy_build=str(np.__config__.show(mode="dicts")),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )


def run(repo, evidence, output, workers):
    if not 1 <= workers <= 8:
        raise ValueError("Expected 1..8 workers")
    output.mkdir(parents=True, exist_ok=False)
    plan = read_plan(evidence)
    identity = checkpoint_id(fingerprint(plan), read_runtime(evidence))
    with TemporaryDirectory(prefix="ofb-extra232-") as temp:
        root = Path(temp).resolve()
        start = time.perf_counter()
        specs = panel.source(repo, root)
        source_s = time.perf_counter() - start
        # Process startup and JIT are included in this one-off wall time.
        start = time.perf_counter()
        peak = tree_rss()
        rows = []
        with ProcessPoolExecutor(
            workers,
            initializer=initialize,
            initargs=(str(root), specs[INDEX]),
        ) as pool:
            pending = {
                pool.submit(run_block, (str(evidence), identity, b)) for b in range(60)
            }
            while pending:
                from concurrent.futures import FIRST_COMPLETED, wait

                done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
                peak = max(peak, tree_rss())
                for f in done:
                    try:
                        rows.append(f.result())
                    except Exception as exc:
                        rows.append(
                            dict(block=-1, status="worker_failed", error=repr(exc)),
                        )
        wall = time.perf_counter() - start
    rows.sort(key=lambda r: r["block"])
    (output / "blocks.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
    good = [r for r in rows if r["status"] == "ok"]
    timings = (
        [sum(r["continuation_s"][i] for r in good) for i in range(REPS)] if good else []
    )
    summary = dict(
        schema="extra232-v1",
        method=METHOD,
        p03_revision=plan["revision"],
        source_hash=plan["source_hash"],
        machine=platform.platform(),
        processor=platform.processor(),
        logical_cpus=os.cpu_count(),
        python=platform.python_version(),
        numpy=np.__version__,
        workers=workers,
        machine_card=machine_card(),
        threads_per_worker=1,
        blocks=60,
        repetitions=REPS,
        success=len(good),
        failed=len(rows) - len(good),
        source_s=source_s,
        pool_wall_s=wall,
        sampled_tree_peak_rss_bytes=peak,
        continuation_sum_s=timings,
        median_continuation_sum_s=statistics.median(timings) if timings else None,
        prefix_sum_s=sum(r["prefix_s"] for r in good),
        max_error_hz=max((r["max_error_hz"] for r in good), default=None),
        records_per_second=len(good) / wall if wall else None,
    )
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    with (output / "timings.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "block",
                "repetition",
                "continuation_s",
                "prefix_s",
                "input_sha256",
                "status",
            ],
        )
        for r in rows:
            if r["status"] == "ok":
                for i, value in enumerate(r["continuation_s"]):
                    w.writerow(
                        [
                            r["block"],
                            i,
                            value,
                            r["prefix_s"],
                            r["input_sha256"],
                            r["status"],
                        ],
                    )
            else:
                w.writerow([r["block"], "", "", "", "", r["status"]])
    print(json.dumps(summary), flush=True)
    if len(good) != 60:
        raise RuntimeError("Incomplete benchmark; failures retained")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--paper-repo", type=Path, required=True)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    run(
        args.paper_repo.resolve(),
        args.evidence.resolve(),
        args.output.resolve(),
        args.workers,
    )
