"""Paired dual-clock compute-model overhead benchmark.

Each condition is timed with both perf_counter_ns (wall) and
process_time_ns (process CPU). After unmeasured AB and BA warmups, measured
pair order alternates AB, BA. The estimand is the median of block overheads;
each block is the geometric mean of the two adjacent opposite-order model /
baseline wall ratios, minus one. The interval is a conservative exact
binomial order-statistic interval for that median. Runs with too few blocks
have null bounds and are inconclusive.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import statistics
import time

import numpy as np

from openfreqbench.application.clock_simulation import (
    ClockSimulationConfig,
    simulate_dual_clock,
)
from openfreqbench.application.compute_model import ComputeModelConfig
from openfreqbench.core.pmu_frames import PMU_Input

THRESHOLD = 0.05


def _workload(samples: np.ndarray) -> float:
    spectrum = np.fft.rfft(samples, axis=1)
    return float(np.mean(np.abs(spectrum) ** 2))


def _run(samples: np.ndarray, timestamps: list[float], model_enabled: bool) -> int:
    frames = [
        PMU_Input(timestamp, (float(index),))
        for index, timestamp in enumerate(timestamps)
    ]
    cursor = 0

    def update(_: PMU_Input) -> float:
        nonlocal cursor
        score = _workload(samples[cursor % len(samples)])
        cursor += 1
        return score

    result = simulate_dual_clock(
        frames,
        update,
        10_000,
        config=ClockSimulationConfig(
            sample_period_ns=1_000_000,
            compute_model_enabled=model_enabled,
            compute_model=(
                ComputeModelConfig(deadtime_ns=1_000, fast_mode=True, seed=27)
                if model_enabled
                else None
            ),
        ),
    )
    rows = len(result.rows)
    if cursor != len(timestamps) or rows != len(timestamps):
        raise RuntimeError(
            f"expected {len(timestamps)} processed frames, got cursor={cursor}, rows={rows}",
        )
    return rows


def _measure(
    samples: np.ndarray,
    timestamps: list[float],
    enabled: bool,
    frames: int,
) -> dict[str, int]:
    wall_start = time.perf_counter_ns()
    cpu_start = time.process_time_ns()
    processed = _run(samples, timestamps, enabled)
    cpu = time.process_time_ns() - cpu_start
    wall = time.perf_counter_ns() - wall_start
    if wall <= 0:
        raise RuntimeError("A positive elapsed time is required")
    if processed != frames:
        raise RuntimeError(f"expected {frames} processed frames, got {processed}")
    return {"wall_ns": wall, "cpu_ns": cpu}


def _ratio_overhead(model: int, baseline: int) -> float | None:
    return (model - baseline) / baseline if baseline else None


def _median_interval(values: list[float]) -> tuple[float | None, float | None]:
    """Central, conservative 95% exact binomial interval for a population median."""
    n = len(values)
    # Choose the narrowest symmetric order interval whose exact binomial
    # coverage is at least 95%. (For 30 blocks this is order stats 10 and 21.)
    probs = [math.comb(n, j) / (2**n) for j in range(n + 1)]
    tails = []
    cdf = 0.0
    for p in probs:
        tails.append(cdf)
        cdf += p
    candidates = [k for k in range(1, (n + 1) // 2 + 1) if 1 - 2 * tails[k] >= 0.95]
    if not candidates:
        return None, None
    k = max(candidates)
    ordered = sorted(values)
    return ordered[k - 1], ordered[n - k]


def classify(
    blocks: list[float],
    order_gap: float,
    threshold: float = THRESHOLD,
) -> dict[str, object]:
    estimate = statistics.median(blocks) if blocks else None
    lower, upper = _median_interval(blocks)
    if (
        lower is not None
        and lower > threshold
        and not math.isclose(lower, threshold, rel_tol=1e-12, abs_tol=1e-12)
    ):
        status = "fail"
    elif (
        upper is not None
        and (
            upper <= threshold
            or math.isclose(upper, threshold, rel_tol=1e-12, abs_tol=1e-12)
        )
        and abs(order_gap) <= 0.10
    ):
        status = "pass"
    else:
        status = "inconclusive"
    return {
        "estimate_fraction": estimate,
        "lower_95_fraction": lower,
        "upper_95_fraction": upper,
        "order_gap_fraction": order_gap,
        "status": status,
    }


def _host() -> str:
    try:
        if platform.system() == "Windows":
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except (OSError, IndexError):
        pass
    return platform.processor() or platform.machine()


def benchmark(
    *,
    frames: int = 320,
    repetitions: int = 60,
    seed: int = 812,
) -> dict[str, object]:
    """Run repetitions measured AB/BA pairs (must be positive and even)."""
    if frames < 1 or repetitions < 2 or repetitions % 2:
        raise ValueError(
            "frames must be positive and repetitions must be positive and even",
        )
    rng = np.random.default_rng(seed)
    samples = rng.normal(size=(frames, 8, 4096))
    timestamps = [index / 1_000 for index in range(frames)]
    start_elapsed = time.perf_counter()
    # Fixed, unmeasured warmup in both orders.
    for order in (False, True):
        for enabled in (False, True) if not order else (True, False):
            _run(samples, timestamps, enabled)
    records: list[dict[str, object]] = []
    for i in range(repetitions):
        order = "AB" if i % 2 == 0 else "BA"
        enableds = (False, True) if order == "AB" else (True, False)
        measured = [
            _measure(samples, timestamps, enabled, frames) for enabled in enableds
        ]
        base, model = measured if order == "AB" else measured[::-1]
        records.append(
            {
                "pair": i + 1,
                "order": order,
                "baseline": base,
                "model": model,
                "wall_overhead_fraction": _ratio_overhead(
                    model["wall_ns"],
                    base["wall_ns"],
                ),
                "cpu_overhead_fraction": _ratio_overhead(
                    model["cpu_ns"],
                    base["cpu_ns"],
                ),
            },
        )
    elapsed = time.perf_counter() - start_elapsed
    blocks = []
    for i in range(0, len(records), 2):
        r1, r2 = records[i : i + 2]
        mprod = r1["model"]["wall_ns"] * r2["model"]["wall_ns"]
        bprod = r1["baseline"]["wall_ns"] * r2["baseline"]["wall_ns"]
        blocks.append((mprod - bprod) / (math.sqrt(mprod * bprod) + bprod))
    ab = [r["wall_overhead_fraction"] for r in records if r["order"] == "AB"]
    ba = [r["wall_overhead_fraction"] for r in records if r["order"] == "BA"]
    order_gap = statistics.median(ab) - statistics.median(ba)
    decision = classify(blocks, order_gap)
    baseline = [r["baseline"]["wall_ns"] for r in records]
    modeled = [r["model"]["wall_ns"] for r in records]
    # Preserve legacy fields while exposing the legacy ratio-of-medians estimand.
    return {
        "workload": "8 channels x 4096 samples, rFFT power mean per frame",
        "frames_per_run": frames,
        "alternating_repetitions_per_mode": repetitions,
        "baseline_median_ns": statistics.median(baseline),
        "model_median_ns": statistics.median(modeled),
        "overhead_fraction": statistics.median(modeled) / statistics.median(baseline)
        - 1,
        "baseline_samples_ns": baseline,
        "model_samples_ns": modeled,
        "threshold_fraction": THRESHOLD,
        "protocol": "unmeasured AB then BA warmup; measured alternating AB/BA pairs; two-pair geometric-mean wall ratios; median block estimate; exact binomial median interval",
        "pairs": records,
        "blocks_wall_overhead_fraction": blocks,
        "decision": decision,
        "host_cpu": _host(),
        "os": platform.platform(),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "seed": seed,
        "clock_sources": {
            "wall": "time.perf_counter_ns",
            "cpu": "time.process_time_ns",
        },
        "process_affinity": (
            sorted(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else None
        ),
        "ab_wall_overhead_median_fraction": statistics.median(ab),
        "ba_wall_overhead_median_fraction": statistics.median(ba),
        "thread_environment": {
            k: os.environ.get(k)
            for k in (
                "OPENBLAS_NUM_THREADS",
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS",
            )
        },
        "elapsed_seconds": elapsed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=320)
    parser.add_argument("--repetitions", type=int, default=60)
    parser.add_argument("--seed", type=int, default=812)
    parser.add_argument("--output", type=str)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = benchmark(frames=args.frames, repetitions=args.repetitions, seed=args.seed)
    rendered = json.dumps(report, indent=2)
    if args.output:
        with open(args.output, "x", encoding="utf-8") as f:
            f.write(rendered + "\n")
    print(rendered)
    if args.check:
        raise SystemExit(
            {"pass": 0, "fail": 1, "inconclusive": 2}[report["decision"]["status"]],
        )


if __name__ == "__main__":
    main()
