"""Time fresh F34 predictions, alternating the guarded and frozen CPU solvers.

The full campaign still uses one inner math thread per process. This separate
experiment tests thread scheduling on independent complete records.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
from scripts.subspace244 import SIZES
from scripts.subspace_backend244 import Sliding
from threadpoolctl import threadpool_limits

from openfreqbench.application.panel_protocol import MODULES, fingerprint, plan
from openfreqbench.application.panel_signals import generate
from openfreqbench.runners import panel


def check(actual, expected):
    if (
        actual.shape != expected.shape
        or np.isinf(actual).any()
        or np.isinf(expected).any()
        or not np.array_equal(np.isfinite(actual), np.isfinite(expected))
        or not np.isfinite(actual).any()
        or not np.allclose(actual, expected, atol=1e-8, rtol=1e-10, equal_nan=True)
    ):
        raise ValueError("Prediction or support changed")
    return float(np.nanmax(np.abs(actual - expected)))


def run(paper_repo, output, power):
    output.mkdir(parents=True, exist_ok=False)
    cases = ("F34", "F01", "F19", "F31")
    signals = {c: generate(c, 0)[:2] for c in cases}
    policy = dict(
        cases=cases,
        block=0,
        power=power,
        threads=[1, 2, 4],
        blas_threads=1,
        paired_trials=6,
        thread_trials=3,
        methods=list(SIZES),
    )
    (output / "policy.json").write_text(json.dumps(policy, indent=2), encoding="utf8")
    with TemporaryDirectory() as name:
        root = Path(name)
        specs = panel.source(paper_repo.resolve(), root)
        panel._init(name, specs)
        with threadpool_limits(limits=1):

            def predict(method, case, fast):
                t, x = signals[case]
                cls, kw = panel._classes[MODULES.index(method)]
                obj = Sliding(method) if fast else cls(**kw)
                return obj.estimate(t.copy(), x.copy())

            reference = {}
            pairs = []
            parallel = []
            for method in SIZES:
                for case in cases:
                    ref = predict(method, case, False)
                    reference[method, case] = ref
                    check(predict(method, case, True), ref)
                for trial in range(policy["paired_trials"]):
                    times = {}
                    for fast in (False, True) if trial % 2 == 0 else (True, False):
                        t0 = perf_counter()
                        arr = predict(method, "F34", fast)
                        times[fast] = perf_counter() - t0
                        delta = check(arr, reference[method, "F34"])
                        if fast:
                            maximum = delta
                    pairs.append(
                        dict(
                            method=method,
                            trial=trial,
                            reference_s=times[False],
                            optimized_s=times[True],
                            ratio=times[False] / times[True],
                            max_hz=maximum,
                        ),
                    )

            def optimized(job):
                return predict(*job, True)

            jobs = list(reference)
            for trial in range(policy["thread_trials"]):
                for workers in policy["threads"][trial:] + policy["threads"][:trial]:
                    t0 = perf_counter()
                    with ThreadPoolExecutor(max_workers=workers) as pool:
                        values = list(pool.map(optimized, jobs))
                    elapsed = perf_counter() - t0
                    error = max(
                        check(v, reference[key])
                        for key, v in zip(jobs, values, strict=True)
                    )
                    parallel.append(
                        dict(
                            trial=trial,
                            threads=workers,
                            wall_s=elapsed,
                            max_hz=error,
                        ),
                    )
    ratios = {m: median(r["ratio"] for r in pairs if r["method"] == m) for m in SIZES}
    wall = {
        str(k): median(r["wall_s"] for r in parallel if r["threads"] == k)
        for k in policy["threads"]
    }
    result = dict(
        policy=policy,
        protocol=fingerprint(plan(specs)),
        pairs=pairs,
        parallel=parallel,
        median_factors=ratios,
        median_wall_s=wall,
    )
    (output / "report.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
    print(ratios, wall)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--paper-repo", type=Path, required=True)
    p.add_argument("--power", required=True)
    p.add_argument("--output", type=Path, required=True)
    run(**vars(p.parse_args()))
