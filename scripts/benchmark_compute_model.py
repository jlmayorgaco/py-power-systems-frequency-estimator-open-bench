"""Alternating baseline/model-on benchmark for clock simulation overhead.

Run with ``.venv-ofb/Scripts/python.exe scripts/benchmark_compute_model.py``.
The workload represents an eight-channel, 4096-sample spectral feature step
for every frame; report medians from alternating paired runs to reduce drift.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time

import numpy as np

from openfreqbench.application.clock_simulation import (
    ClockSimulationConfig,
    simulate_dual_clock,
)
from openfreqbench.application.compute_model import ComputeModelConfig
from openfreqbench.core.pmu_frames import PMU_Input


def _workload(samples: np.ndarray) -> float:
    """Small multichannel spectral feature workload with stable input data."""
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
    return len(result.rows)


def benchmark(
    *,
    frames: int = 320,
    repetitions: int = 8,
    seed: int = 812,
) -> dict[str, object]:
    """Measure alternating paired runs and return medians and overhead ratio."""
    if frames < 1 or repetitions < 6:
        raise ValueError("frames must be positive and repetitions must be at least six")
    rng = np.random.default_rng(seed)
    # 8 channels x 4096 samples approximates a modest PMU spectral feature pass.
    samples = rng.normal(size=(frames, 8, 4096))
    timestamps = [index / 1_000 for index in range(frames)]
    baseline: list[int] = []
    modeled: list[int] = []
    for repetition in range(repetitions):
        pair = ((False, baseline), (True, modeled))
        if repetition % 2:
            pair = ((True, modeled), (False, baseline))
        for enabled, target in pair:
            start = time.perf_counter_ns()
            processed = _run(samples, timestamps, enabled)
            target.append(time.perf_counter_ns() - start)
            if processed != frames:
                raise RuntimeError(
                    f"expected {frames} processed frames, got {processed}",
                )
    baseline_median = statistics.median(baseline)
    modeled_median = statistics.median(modeled)
    return {
        "workload": "8 channels x 4096 samples, rFFT power mean per frame",
        "frames_per_run": frames,
        "alternating_repetitions_per_mode": repetitions,
        "baseline_median_ns": baseline_median,
        "model_median_ns": modeled_median,
        "overhead_fraction": (modeled_median - baseline_median) / baseline_median,
        "baseline_samples_ns": baseline,
        "model_samples_ns": modeled,
        "threshold_fraction": 0.05,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=320)
    parser.add_argument("--repetitions", type=int, default=8)
    parser.add_argument("--seed", type=int, default=812)
    args = parser.parse_args()
    report = benchmark(frames=args.frames, repetitions=args.repetitions, seed=args.seed)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
