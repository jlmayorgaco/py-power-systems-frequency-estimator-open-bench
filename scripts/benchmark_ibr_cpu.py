"""Alternate the original native loop with bounded CPU waves on the same IBR study."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
from time import perf_counter_ns

import numpy as np

from openfreqbench.adapters.native import NativeBackend
from openfreqbench.runners.ibr_parallel import run_native_ibr
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def sweep(native, runs, workers):
    scenario = IbrFaultV1(duration_s=1.6)
    if workers == 0:
        return run_registered_pairs(
            scenario,
            ["ZeroCrossing", "EKF_Freq"],
            master_seed=42,
            n_runs=runs,
            method_factory=native,
        )
    return run_native_ibr(
        scenario,
        native,
        master_seed=42,
        n_runs=runs,
        workers=workers,
    )


def verify(a, b):
    for field in ("seed", "scenario_id", "fs_hz", "nominal_hz", "event_s"):
        if getattr(a.case, field) != getattr(b.case, field):
            raise ValueError(field)
    if a.signal_sha256 != b.signal_sha256 or b.signal_sha256 != b.case.signal_sha256():
        raise ValueError("Input hash mismatch")
    for field in ("t_s", "v_pu", "reference_hz"):
        np.testing.assert_array_equal(getattr(a.case, field), getattr(b.case, field))
    for x, y in zip(a.predictions, b.predictions, strict=True):
        if (x.method_id, x.backend, x.scores) != (y.method_id, y.backend, y.scores):
            raise ValueError("Prediction or metric mismatch")
        np.testing.assert_array_equal(x.frequency_hz, y.frequency_hz)
        np.testing.assert_array_equal(x.valid, y.valid)


def measure(native, runs, repeats, choices, materialize):
    timings = {w: [] for w in choices}
    for i in range(-1, repeats):
        order = choices[i % len(choices) :] + choices[: i % len(choices)]
        for workers in order:
            start = perf_counter_ns()
            trials = sweep(native, runs, workers)
            if materialize:
                items = list(trials)
                count = len(items)
            else:
                count = sum(1 for _ in trials)
            elapsed = (perf_counter_ns() - start) / 1e6
            if count != runs:
                raise ValueError("Unexpected number of trials")
            if materialize:
                del items
            if i >= 0:
                timings[workers].append(elapsed)
    result = {}
    for workers, times in timings.items():
        p10, median, p90 = np.percentile(times, [10, 50, 90])
        result[str(workers)] = {
            "median_ms": median,
            "p10_ms": p10,
            "p90_ms": p90,
            "ratio": np.median(timings[0]) / median,
            "wall_ms": times,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    native = NativeBackend(args.library)
    choices = [0, 1, 2, 4, 8]
    for workers in choices[1:]:
        for a, b in zip(sweep(native, 8, 0), sweep(native, 8, workers), strict=True):
            verify(a, b)
    short = measure(native, 8, 30, choices, True)
    print(
        "8 seeds, median ms",
        {k: round(v["median_ms"], 3) for k, v in short.items()},
        flush=True,
    )
    large = measure(native, 1000, 3, [0, 4, 8], False)
    print(
        "1000 seeds, median ms",
        {k: round(v["median_ms"], 3) for k, v in large.items()},
        flush=True,
    )
    verified = 0
    for a, b, c in zip(
        sweep(native, 1000, 0),
        sweep(native, 1000, 4),
        sweep(native, 1000, 8),
        strict=True,
    ):
        verify(a, b)
        verify(a, c)
        verified += 1
    if verified != 1000:
        raise ValueError("Incomplete validation")
    report = {
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "library_sha256": sha256(native.path.read_bytes()).hexdigest(),
        "baseline": "0 denotes run_registered_pairs, same C++ kernels",
        "scenario": "IBR_Fault_v1",
        "fs_hz": 10000,
        "samples": 16000,
        "master_seed": 42,
        "methods": ["ZeroCrossing", "EKF_Freq"],
        "verified_seeds_4_and_8": verified,
        "materialized_8_seeds": short,
        "streaming_1000_seeds": large,
    }
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            f.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    else:
        print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
