"""Time paired grouped and original-order Prony replays after a separate warmup.

Use a single fresh interpreter for this command. The six pairs intentionally
stress a reusable history interrupted by one different signal. They do not
estimate throughput of the full panel or of a production PMU.
"""

from __future__ import annotations

import argparse
from importlib import import_module
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import time

import numpy as np
from scripts.instrument275 import counterexamples
from scripts.prony_prefix275 import schedule, write
from threadpoolctl import threadpool_info

from openfreqbench.application.panel_protocol import (
    MODULES,
    REV,
    checkpoint_id,
    fingerprint,
    plan,
)
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)
from openfreqbench.runners import panel

CASES = ("F25", "F26", "F27")
PRONY = MODULES.index("prony")


def load_block(folder, identity, hashes, block):
    traces = {}
    for name in CASES:
        record = read_record(folder, name, block, identity)
        if (
            record.trace_sha256 != hashes[f"{name}-{block:02}"]
            or record.failures[PRONY]
        ):
            raise ValueError("Unexpected Prony reference or failure")
        traces[name] = record
    return traces


def replay(block, traces, grouped):
    estimator, kwargs = panel._classes[PRONY]
    panel._prefix.clear()
    start = time.perf_counter()
    names = schedule(block, CASES) if grouped else CASES
    planned = time.perf_counter()
    values = {}
    for name in names:
        r = traces[name]
        values[name] = panel._predict(PRONY, estimator, kwargs, r.time, r.voltage)
    elapsed = time.perf_counter() - start
    if set(values) != set(CASES) or len(names) != len(CASES):
        raise ValueError("Expected exactly one result for each case")
    for name, actual in values.items():
        expected = traces[name].predictions[PRONY]
        if not np.array_equal(actual, expected, equal_nan=True):
            raise ValueError(f"Prony disagreement for {name}-{block:02}")
    return {
        "grouped": grouped,
        "order": list(names),
        "plan_s": planned - start,
        "elapsed_s": elapsed,
    }


def run(args):
    poles = args.output.with_suffix(".poles.json")
    for path in (args.output, poles):
        if path.exists():
            raise FileExistsError(path)
    base = args.baseline.resolve()
    digest, _, hashes = verified_inventory(base, args.expected_sha256)
    profile = read_plan(base)
    runtime = read_runtime(base)
    if fingerprint([fingerprint(profile), runtime, hashes]) != digest:
        raise ValueError("Baseline changed after verification")
    identity = checkpoint_id(fingerprint(profile), runtime)
    pairs = []
    with TemporaryDirectory(prefix="ofb-paired-") as directory:
        specs = panel.source(args.paper_repo.resolve(), Path(directory))
        if fingerprint(plan(specs)) != fingerprint(profile):
            raise ValueError("Expected frozen #209 protocol")
        panel._init(directory, specs)
        core = import_module("estimators.prony")._prony_svd_core
        if not hasattr(core, "signatures"):
            raise ValueError("The P03 comparison requires Numba JIT")
        observed = panel.environment()
        observed["adapter_sha256"] = fingerprint(
            [
                Path(panel.__file__).read_text(encoding="utf8"),
                Path(panel.generate.__code__.co_filename).read_text(encoding="utf8"),
            ],
        )
        if any(value != runtime[key] for key, value in observed.items()):
            raise ValueError("Different numerical environment")
        warmup = replay(59, load_block(base, identity, hashes, 59), False)
        blas = [
            entry["num_threads"]
            for entry in threadpool_info()
            if entry["user_api"] == "blas"
        ]
        if not blas or set(blas) != {1}:
            raise ValueError("BLAS must use one thread")
        for block in range(6):
            traces = load_block(base, identity, hashes, block)
            order = (False, True) if block % 2 == 0 else (True, False)
            trials = [replay(block, traces, grouped) for grouped in order]
            by_group = {trial["grouped"]: trial["elapsed_s"] for trial in trials}
            pairs.append(
                {
                    "block": block,
                    "trials": trials,
                    "ratio": by_group[False] / by_group[True],
                    "input_sha256": {
                        name: record.input_sha256 for name, record in traces.items()
                    },
                },
            )
            print(f"Pair {block + 1}: {pairs[-1]['ratio']:.3f}x", flush=True)
        write(poles, {"revision": REV, "blas_threads": blas, **counterexamples(core)})
    write(
        args.output,
        {
            "baseline_sha256": digest,
            "p03_revision": REV,
            "environment": observed,
            "blas_threads": blas,
            "warmup_block_59": warmup,
            "pairs": pairs,
            "median_ratio": median(pair["ratio"] for pair in pairs),
            "grouped_faster": sum(pair["ratio"] > 1 for pair in pairs),
            "verified_predictions": len(pairs) * 2 * len(CASES),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())
