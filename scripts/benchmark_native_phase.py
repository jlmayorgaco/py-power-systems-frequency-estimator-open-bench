"""Compare two native builds on the same paired IBR study."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from time import perf_counter_ns, process_time_ns
from typing import Any

import numpy as np

from openfreqbench.adapters.native import NativeBackend
from openfreqbench.application.paired import PairedTrial
from openfreqbench.runners.ibr_parallel import run_native_ibr
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def _cpu_model() -> str | None:
    model = platform.processor()
    cpuinfo = Path("/proc/cpuinfo")
    if not model and cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf8").splitlines():
            if line.startswith("model name") and ":" in line:
                return line.split(":", 1)[1].strip()
    return model or None


def _check(left: PairedTrial, right: PairedTrial) -> None:
    if (
        left.case.seed != right.case.seed
        or left.signal_sha256 != right.signal_sha256
        or left.expected != right.expected
        or left.failures != right.failures
    ):
        raise ValueError("Trial identity or failure mismatch")
    for field in ("t_s", "v_pu", "reference_hz"):
        np.testing.assert_array_equal(
            getattr(left.case, field),
            getattr(right.case, field),
        )
    for a, b in zip(left.predictions, right.predictions, strict=True):
        if (a.method_id, a.backend, a.scores) != (b.method_id, b.backend, b.scores):
            raise ValueError("Prediction metadata or score mismatch")
        np.testing.assert_array_equal(a.frequency_hz, b.frequency_hz)
        np.testing.assert_array_equal(a.valid, b.valid)


def benchmark(baseline: NativeBackend, candidate: NativeBackend) -> dict[str, Any]:
    """Check parity, then time alternating full streams with no rendering or I/O."""
    scenario = IbrFaultV1(duration_s=1.6)

    def run(backend: NativeBackend, n: int, workers: int) -> Iterator[PairedTrial]:
        return run_native_ibr(
            scenario,
            backend,
            master_seed=42,
            n_runs=n,
            workers=workers,
        )

    for workers in (1, 2, 4):
        for a, b in zip(run(baseline, 32, 1), run(candidate, 32, workers), strict=True):
            _check(a, b)
    timings: dict[str, list[dict[str, Any]]] = {}
    for workers in (1, 4):
        pairs = []
        for repeat in range(-2, 20):
            order = (
                ("baseline", "candidate")
                if repeat % 2 == 0
                else ("candidate", "baseline")
            )
            pair: dict[str, Any] = {"order": order}
            for label in order:
                backend = baseline if label == "baseline" else candidate
                wall, cpu = perf_counter_ns(), process_time_ns()
                count = sum(1 for _ in run(backend, 128, workers))
                elapsed = {
                    "wall_ns": perf_counter_ns() - wall,
                    "cpu_ns": process_time_ns() - cpu,
                }
                if count != 128:
                    raise ValueError("Incomplete workload")
                pair[label] = elapsed
            if repeat >= 0:
                pairs.append(pair)
        timings[str(workers)] = pairs
    summary: dict[str, Any] = {}
    for worker_key, pairs in timings.items():
        summary[worker_key] = {}
        for clock in ("wall_ns", "cpu_ns"):
            base = np.array([p["baseline"][clock] for p in pairs], dtype=float)
            new = np.array([p["candidate"][clock] for p in pairs], dtype=float)
            summary[worker_key][clock] = {
                "baseline_p10_median_p90": np.percentile(base, [10, 50, 90]).tolist(),
                "candidate_p10_median_p90": np.percentile(new, [10, 50, 90]).tolist(),
                "paired_change_percent_median": float(
                    np.median((new / base - 1) * 100),
                ),
            }
    return {
        "schema": "ofb-native-phase-benchmark-v1",
        "environment": {
            "os": platform.system(),
            "architecture": platform.machine(),
            "cpu_model": _cpu_model(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "numpy": np.__version__,
        },
        "libraries_sha256": {
            name: sha256(backend.path.read_bytes()).hexdigest()
            for name, backend in (("baseline", baseline), ("candidate", candidate))
        },
        "workload": {
            "scenario": "IBR_Fault_v1",
            "fs_hz": 10000,
            "duration_s": 1.6,
            "master_seed": 42,
            "realizations": 128,
            "methods": ["ZeroCrossing", "EKF_Freq"],
            "warmups": 2,
            "pairs": 20,
            "parity_seeds": 32,
            "parity_workers": [1, 2, 4],
            "boundary": "complete streaming runner including scoring and hashing",
        },
        "summary": summary,
        "pairs": timings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-library", type=Path, required=True)
    parser.add_argument("--candidate-library", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = benchmark(
        NativeBackend(args.baseline_library),
        NativeBackend(args.candidate_library),
    )
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
