"""Time five shuffled rounds of 60 verified, warmed P03 Koopman continuations."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, wait
from contextlib import ExitStack
from copy import deepcopy
import csv
import json
import os
from pathlib import Path
import platform
import statistics
from tempfile import TemporaryDirectory
import time

import numpy as np
import psutil
from scripts import profile232_extra as extra

from openfreqbench.application.panel_protocol import checkpoint_id, fingerprint
from openfreqbench.io.panel import read_plan, read_record, read_runtime
from openfreqbench.runners import panel

N = 60
REPEATS = 5
CACHE = {}


def order():
    rng = np.random.default_rng(232228)
    return [rng.permutation(N).tolist() for _ in range(REPEATS)]


def validate(actual, expected, atol=1e-8, rtol=1e-10):
    if actual.shape != expected.shape or not np.isfinite(expected).any():
        raise ValueError("Invalid campaign shape or empty prediction")
    np.testing.assert_array_equal(np.isfinite(actual), np.isfinite(expected))
    np.testing.assert_allclose(actual, expected, equal_nan=True, atol=atol, rtol=rtol)
    finite = np.isfinite(expected)
    return float(np.max(np.abs(actual[finite] - expected[finite])))


def continue_record(prefix, model, tail):
    return np.concatenate(
        (prefix, np.asarray(deepcopy(model).step_vectorized(tail.copy()))),
    )


def prepare(folder, spec, evidence, identity, index, workers):
    extra.initialize(folder, spec)
    # Warm each assigned record exactly once in the owning process.
    for block in range(index, N, workers):
        record = read_record(Path(evidence), "F34", block, identity)
        model = extra.MODEL(**extra.PARAMS)
        prefix = np.asarray(
            model.estimate(record.time[:3000].copy(), record.voltage[:3000].copy()),
        )
        tail = record.voltage[3000:].copy()
        prediction = continue_record(prefix, model, tail)
        delta = validate(prediction, record.predictions[extra.INDEX])
        CACHE[block] = (record.input_sha256, prefix, model, tail, prediction, delta)


def ready():
    return len(CACHE)


def sample(block):
    sha, prefix, model, tail, expected, delta = CACHE[block]
    start = time.perf_counter_ns()
    actual = continue_record(prefix, model, tail)
    ns = time.perf_counter_ns() - start
    validate(actual, expected, atol=0.0, rtol=0.0)
    return dict(
        block=block,
        input_sha256=sha,
        elapsed_ns=ns,
        max_drift_hz=delta,
        pid=os.getpid(),
    )


def stats(values):
    return dict(min=min(values), median=statistics.median(values), max=max(values))


def run(repo, evidence, output, workers):
    if not 1 <= workers <= 8:
        raise ValueError("Expected one to eight workers")
    output.mkdir(parents=True, exist_ok=False)
    plan = read_plan(evidence)
    identity = checkpoint_id(fingerprint(plan), read_runtime(evidence))
    rows = []
    rounds = []
    peak = 0
    psutil.cpu_percent()
    with TemporaryDirectory(prefix="ofb-232-") as tmp:
        root = Path(tmp).resolve()
        specs = panel.source(repo, root)
        start = time.perf_counter()
        with ExitStack() as stack:
            pools = [
                stack.enter_context(
                    ProcessPoolExecutor(
                        1,
                        initializer=prepare,
                        initargs=(
                            str(root),
                            specs[extra.INDEX],
                            str(evidence),
                            identity,
                            i,
                            workers,
                        ),
                    ),
                )
                for i in range(workers)
            ]
            priming = [pool.submit(ready) for pool in pools]
            while any(not f.done() for f in priming):
                wait(priming, timeout=0.1)
                peak = max(peak, extra.tree_rss())
            if sum(job.result() for job in priming) != N:
                raise RuntimeError("Incomplete warm-up")
            startup = time.perf_counter() - start
            for i, blocks in enumerate(order()):
                start = time.perf_counter()
                jobs = [pools[b % workers].submit(sample, b) for b in blocks]
                while any(not f.done() for f in jobs):
                    wait(jobs, timeout=0.1)
                    peak = max(peak, extra.tree_rss())
                elapsed = time.perf_counter() - start
                observed = [job.result() for job in jobs]
                if [r["block"] for r in observed] != blocks:
                    raise RuntimeError("Unexpected schedule")
                rows.extend(
                    dict(round=i, position=j, **row) for j, row in enumerate(observed)
                )
                rounds.append(elapsed)
    with (output / "rounds.csv").open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    card = dict(
        p03=plan["revision"],
        shape=[N, 8001],
        dtype="float64",
        prefix=3000,
        repeats=REPEATS,
        workers=workers,
        cpu=platform.processor(),
        python=platform.python_version(),
        numpy=np.__version__,
        omp=os.environ.get("OMP_NUM_THREADS"),
        blas=os.environ.get("OPENBLAS_NUM_THREADS"),
        startup_and_warmup_s=startup,
        round_wall_seconds=rounds,
        wall_s=stats(rounds),
        records_per_s=stats([N / s for s in rounds]),
        task_ns=stats([r["elapsed_ns"] for r in rows]),
        peak_sampled_rss=peak,
        cpu_percent=psutil.cpu_percent(),
        max_drift_hz=max(r["max_drift_hz"] for r in rows),
        completed=len(rows),
        missing=N * REPEATS - len(rows),
        bytes_csv=(output / "rounds.csv").stat().st_size,
    )
    (output / "summary.json").write_text(
        json.dumps(card, indent=2) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    run(args.paper_repo, args.baseline, args.output, args.workers)
