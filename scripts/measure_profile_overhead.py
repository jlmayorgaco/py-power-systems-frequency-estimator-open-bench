"""Measure buffered batch-timer overhead around a realistic estimator loop."""

from __future__ import annotations

import argparse
import json
import statistics
import time

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.monophasic.f3_recursive.rdft import RDFTEstimator
from openfreqbench.profiling.buffered import BufferedBatchTimer


def run_trial(
    samples: NDArray[np.float64],
    batch_size: int,
    timed: bool,
) -> tuple[int, list[int]]:
    estimator = RDFTEstimator({"fs": 10_000.0, "window_size": 256, "phase_avg": 8})
    timer = (
        BufferedBatchTimer((len(samples) + batch_size - 1) // batch_size)
        if timed
        else None
    )
    batch_times: list[int] = []
    overall_start = time.perf_counter_ns()
    for start in range(0, len(samples), batch_size):
        stop = min(start + batch_size, len(samples))
        if timer is not None:
            timer.start_batch()
        for index in range(start, stop):
            estimator.update(float(samples[index]))
        if timer is not None:
            timer.stop_batch()
    elapsed = time.perf_counter_ns() - overall_start
    if timer is not None:
        batch_times = [int(value) for value in timer.elapsed_ns()]
    return elapsed, batch_times


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=200_000)
    parser.add_argument("--batch-size", type=int, default=1_000)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    if args.samples < 1 or args.batch_size < 1 or args.repeats < 2:
        parser.error(
            "samples and batch-size must be positive; repeats must be at least 2",
        )

    indexes = np.arange(args.samples, dtype=np.float64)
    signal = np.sin(2.0 * np.pi * 60.0 * indexes / 10_000.0)
    baseline: list[int] = []
    instrumented: list[int] = []
    last_windows: list[int] = []
    for rep in range(args.repeats):
        for timed in (True, False) if rep % 2 else (False, True):
            elapsed, windows = run_trial(signal, args.batch_size, timed)
            if timed:
                instrumented.append(elapsed)
                last_windows = windows
            else:
                baseline.append(elapsed)
    baseline_median = statistics.median(baseline)
    instrumented_median = statistics.median(instrumented)
    overhead_pct = (instrumented_median / baseline_median - 1.0) * 100.0
    print(
        json.dumps(
            {
                "estimator": "RDFTEstimator",
                "signal": "clean 60 Hz sine, 10 kHz sampling",
                "samples_per_trial": args.samples,
                "batch_size_samples": args.batch_size,
                "repeats": args.repeats,
                "windows_per_trial": len(last_windows),
                "window_p50_ns": float(np.percentile(last_windows, 50)),
                "window_p95_ns": float(np.percentile(last_windows, 95)),
                "baseline_median_ns": baseline_median,
                "instrumented_median_ns": instrumented_median,
                "measured_overhead_pct": overhead_pct,
                "overhead_budget_pct": 3.0,
                "budget_met": overhead_pct < 3.0,
                "scope": "this runner and workload only",
            },
            indent=2,
        ),
    )


if __name__ == "__main__":
    main()
