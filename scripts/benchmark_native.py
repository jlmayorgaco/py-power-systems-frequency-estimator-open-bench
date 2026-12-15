"""Check numerical parity and time the complete local Q1 paired sweep in memory."""

import argparse
from dataclasses import astuple
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter

import numpy as np

from openfreqbench.adapters.native import NativeBackend
from openfreqbench.runners.paired import registered_method, run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

METHODS = ("ZeroCrossing", "EKF_Freq")
ATOL = 1e-8


def verify(reference, candidate):
    """Abort on any disagreement, including validity, order and window coverage."""
    maxima = dict.fromkeys(METHODS, 0.0)
    max_score_error = 0.0
    for a, b in zip(reference, candidate, strict=True):
        if (a.case.seed, a.signal_sha256) != (b.case.seed, b.signal_sha256):
            raise ValueError("Different inputs")
        np.testing.assert_array_equal(a.case.reference_hz, b.case.reference_hz)
        for name, x, y in zip(METHODS, a.predictions, b.predictions, strict=True):
            if (x.method_id, y.method_id, x.backend, y.backend) != (
                name,
                name,
                "python-sample",
                "cpp-block-v1",
            ):
                raise ValueError("Unexpected method or backend")
            np.testing.assert_array_equal(x.valid, y.valid)
            np.testing.assert_allclose(
                x.frequency_hz,
                y.frequency_hz,
                rtol=0,
                atol=ATOL,
                equal_nan=False,
            )
            maxima[name] = max(
                maxima[name],
                float(np.max(np.abs(x.frequency_hz - y.frequency_hz))),
            )
            for left, right in zip(x.scores, y.scores, strict=True):
                if astuple(left)[:5] != astuple(right)[:5]:
                    raise ValueError("Different window status or counts")
                for u, v in (
                    (left.rmse_hz, right.rmse_hz),
                    (left.peak_hz, right.peak_hz),
                ):
                    if u is None and v is None:
                        continue
                    if u is None or v is None or not abs(u - v) <= ATOL:
                        raise ValueError("Different window metric")
                    max_score_error = max(max_score_error, abs(u - v))
    return {"max_trace_error_hz": maxima, "max_score_error_hz": max_score_error}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--runs", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=6)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs < 1 or args.repeats < 5:
        parser.error("Use positive runs and at least five repeats")
    start = perf_counter()
    native = NativeBackend(args.library)
    load_s = perf_counter() - start
    factories = {"python": registered_method, "cpp": native}
    timings = {k: [] for k in factories}
    first = {}
    for i in range(args.repeats + 1):
        batches = {}
        for k in list(factories) if i % 2 == 0 else list(reversed(factories)):
            start = perf_counter()
            batches[k] = list(
                run_registered_pairs(
                    IbrFaultV1(duration_s=1.6),
                    METHODS,
                    master_seed=42,
                    n_runs=args.runs,
                    method_factory=factories[k],
                ),
            )
            elapsed = perf_counter() - start
            if i == 0:
                first[k] = elapsed
            else:
                timings[k].append(elapsed)
        if len(batches["python"]) != args.runs:
            raise ValueError("Incomplete sweep")
        parity = verify(batches["python"], batches["cpp"])
        sample = batches["python"][0].case
        inputs = [(x.case.seed, x.signal_sha256) for x in batches["python"]]
        if i == 0:
            initial_inputs = inputs
            initial_parity = parity
        elif inputs != initial_inputs or parity != initial_parity:
            raise ValueError("Non-reproducible sweep")
    medians = {k: median(times) for k, times in timings.items()}
    source = Path(__file__).resolve().parents[1] / "native" / "ofb_kernels.cpp"
    report = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "library_sha256": sha256(native.path.read_bytes()).hexdigest(),
        "source_sha256": sha256(source.read_bytes()).hexdigest(),
        "scenario": sample.scenario_id,
        "methods": METHODS,
        "master_seed": 42,
        "samples": sample.t_s.size,
        "fs_hz": sample.fs_hz,
        "inputs": inputs,
        "absolute_tolerance_hz": ATOL,
        **parity,
        "load_s": load_s,
        "first_sweep_s": first,
        "warm_sweeps_s": timings,
        "median_s": medians,
        "ratio": medians["python"] / medians["cpp"],
    }
    result = json.dumps(report, allow_nan=False, indent=2)
    print(result)
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            f.write(result + "\n")


if __name__ == "__main__":
    main()
