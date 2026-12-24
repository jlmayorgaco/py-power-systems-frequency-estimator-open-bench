"""Instrument Prony backends on one verified F34-00 trace.

This measures Python workspace candidates only; it does not time P03 Numba.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import time
from typing import Any

import numpy as np
from scipy import linalg
from scripts.prony275 import FACTORIZATIONS, PronyWorkspace
from threadpoolctl import threadpool_info, threadpool_limits

from openfreqbench.application.panel_protocol import MODULES, checkpoint_id, fingerprint
from openfreqbench.application.panel_signals import FS
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)


def shape(value: Any) -> str:
    dimensions = getattr(value, "shape", None)
    return "x".join(str(x) for x in dimensions) if dimensions is not None else "scalar"


def array_bytes(value: Any) -> int:
    if isinstance(value, np.ndarray):
        return int(value.nbytes)
    if isinstance(value, tuple | list):
        return sum(array_bytes(item) for item in value)
    return 0


def add_shape(table: dict[str, dict[str, int]], value: np.ndarray) -> None:
    key = shape(value)
    row = table.setdefault(key, {"calls": 0, "logical_bytes": 0})
    row["calls"] += 1
    row["logical_bytes"] += int(value.nbytes)


def instrument_backend(
    workspace: PronyWorkspace,
    voltage: np.ndarray,
    dt: float,
    *,
    calibrate: bool = True,
):
    """Run a full trace and count visible LAPACK, allocation, and copy calls."""
    stats: dict[str, Any] = {
        "factorization": workspace.factorization,
        "linalg": {},
        "allocations_by_shape": {},
        "copies_by_shape": {},
        "hankel": {
            "allocation_count": 1,
            "shape": list(workspace.hankel.shape),
            "logical_bytes": int(workspace.hankel.nbytes),
        },
    }
    originals: list[tuple[Any, str, Any]] = []

    def wrap_linalg(module, name):
        original = getattr(module, name)
        originals.append((module, name, original))

        def measured(*args, **kwargs):
            row = stats["linalg"].setdefault(
                name,
                {"calls": 0, "seconds": 0.0, "input_shapes": {}, "output_shapes": {}},
            )
            row["calls"] += 1
            if args:
                key = shape(args[0])
                row["input_shapes"][key] = row["input_shapes"].get(key, 0) + 1
            start = time.perf_counter()
            result = original(*args, **kwargs)
            row["seconds"] += time.perf_counter() - start
            row["output_logical_bytes"] = row.get(
                "output_logical_bytes",
                0,
            ) + array_bytes(result)
            for item in result if isinstance(result, tuple) else (result,):
                if isinstance(item, np.ndarray):
                    key = shape(item)
                    row["output_shapes"][key] = row["output_shapes"].get(key, 0) + 1
                    add_shape(stats["allocations_by_shape"], item)
            return result

        setattr(module, name, measured)

    def wrap_numpy(name, destination):
        original = getattr(np, name)
        originals.append((np, name, original))

        def measured(*args, **kwargs):
            result = original(*args, **kwargs)
            if isinstance(result, np.ndarray):
                if destination == "allocations_by_shape":
                    add_shape(stats[destination], result)
                else:
                    source_arrays = [x for x in args if isinstance(x, np.ndarray)]
                    if not source_arrays or not any(
                        np.shares_memory(result, x) for x in source_arrays
                    ):
                        add_shape(stats[destination], result)
            return result

        setattr(np, name, measured)

    module = linalg if workspace.factorization == "scipy-svd" else np.linalg
    operations = {
        "svd": ("svd", "lstsq", "eigvals"),
        "scipy-svd": ("svd", "lstsq", "eigvals"),
        "gram-eigh": ("eigh", "svd", "lstsq", "eigvals"),
    }[workspace.factorization]
    try:
        for operation in operations:
            wrap_linalg(module, operation)
        for name in ("empty", "empty_like", "zeros", "ones", "full"):
            wrap_numpy(name, "allocations_by_shape")
        for name in ("array", "asarray", "ascontiguousarray", "copy"):
            wrap_numpy(name, "copies_by_shape")

        start = time.perf_counter()
        output = np.full(len(voltage), np.nan, dtype=np.float64)
        held = np.nan
        updates = 0
        window = workspace.window_size
        for end in range(len(voltage)):
            samples_seen = end + 1
            if samples_seen >= window and samples_seen % 10 == 0:
                held, _ = workspace.solve(voltage[end - window + 1 : end + 1], dt)
                updates += 1
            output[end] = held
        wall = time.perf_counter() - start
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)

    if calibrate and updates:
        calibration = fill_calibration(workspace, voltage[:window], updates)
        stats["estimated_total_hankel_fill_seconds"] = (
            calibration["mean_seconds"] * updates
        )
        stats["hankel_fill_calibration"] = calibration
    stats.update(
        wall_seconds=wall,
        update_count=updates,
        output_shape=list(output.shape),
        output_valid=int(np.isfinite(output).sum()),
        hankel_write_calls=updates,
        hankel_logical_write_bytes=updates * int(workspace.hankel.nbytes),
        non_linalg_seconds=max(
            0.0,
            wall - sum(x["seconds"] for x in stats["linalg"].values()),
        ),
    )
    return output, stats


def fill_calibration(workspace: PronyWorkspace, frame: np.ndarray, repetitions: int):
    """Separate repeated write calibration; its time is not part of solve wall."""
    target = np.empty_like(workspace.hankel)
    loops = max(1, min(repetitions, 2000))
    start = time.perf_counter()
    for _ in range(loops):
        for row in range(workspace.L):
            target[row, :] = frame[row : row + workspace.cols]
    elapsed = time.perf_counter() - start
    return {
        "loops": loops,
        "seconds": elapsed,
        "mean_seconds": elapsed / loops,
        "logical_write_bytes_per_loop": int(target.nbytes),
        "scope": "separate fill calibration, excluded from solve wall time",
    }


@threadpool_limits.wrap(limits=1)
def counterexamples():
    """Record observed pole changes, invalidity, and a separate energy selector."""
    t = np.arange(333, dtype=np.float64) / FS

    def tone_sum(*freqs):
        return sum(np.cos(2 * np.pi * f * t) for f in freqs)

    cases = {
        "tone_10_hz_boundary": tone_sum(10),
        "tone_120_hz_boundary": tone_sum(120),
        "mixture_60_83_hz": tone_sum(60, 83),
        "mixture_60_92_hz": tone_sum(60, 92),
        "mixture_60_105_hz": tone_sum(60, 105),
        "gram_underflow_1e-190": 1e-190 * tone_sum(60),
        "near_rank_threshold": tone_sum(60) + 1.2150555958818771e-6 * tone_sum(93),
    }
    rows = []
    for name, frame in cases.items():
        backends = {}
        for backend in FACTORIZATIONS:
            frequency, amplitude = PronyWorkspace(333, 166, 4, backend).solve(
                frame,
                1 / FS,
            )
            backends[backend] = {
                "frequency_hz": float(frequency) if np.isfinite(frequency) else None,
                "amplitude": float(amplitude) if np.isfinite(amplitude) else None,
            }
        rows.append({"case": name, "backends": backends})
    try:
        from scripts.prony_selection import select

        from openfreqbench.application.control_audit import fixture

        with threadpool_limits(limits=1):
            _, sag = fixture("sag")
            frame = sag[1737:2070]
            selection = select(frame, order=4)
            candidate_hz = {
                backend: PronyWorkspace(333, 166, 4, backend).solve(frame, 1 / FS)[0]
                for backend in FACTORIZATIONS
            }
        rows.append(
            {
                "case": "sag_radius_vs_paired_energy_negative_control",
                "blas_threads": 1,
                "radius_hz": selection["radius_hz"],
                "energy_hz": selection["energy_hz"],
                "selection_change_hz": abs(
                    selection["radius_hz"] - selection["energy_hz"],
                ),
                "frame_slice": "fixture('sag')[1737:2070]",
                "workspace_frequencies_hz": {
                    backend: float(value) if np.isfinite(value) else None
                    for backend, value in candidate_hz.items()
                },
                "note": "251 paired-power selector is separate from P03 historical output",
            },
        )
    except (ImportError, ValueError, np.linalg.LinAlgError) as exc:
        rows.append(
            {
                "case": "sag_radius_vs_paired_energy_negative_control",
                "unavailable": type(exc).__name__,
            },
        )
    return {
        "purpose": "diagnostic counterexamples; not accuracy/performance claims",
        "cases": rows,
        "limits": [
            "Synthetic cases do not cover all ranks, conditioning, noise, or BLAS builds.",
            "SciPy-SVD agreement here does not prove universal P03 equivalence.",
            "Energy selector is a separate method, not the historical radius rule.",
        ],
    }


def run(args):
    out = args.output.resolve()
    out.mkdir(exist_ok=False, parents=True)
    base = args.baseline.resolve()
    digest, failures, hashes = verified_inventory(base, args.expected_sha256)
    protocol = read_plan(base)
    runtime = read_runtime(base)
    if fingerprint([fingerprint(protocol), runtime, hashes]) != digest:
        raise ValueError("Baseline metadata changed after inventory verification")
    identity = checkpoint_id(fingerprint(protocol), runtime)
    record = read_record(base, "F34", 0, identity)
    if record.trace_sha256 != hashes.get("F34-00"):
        raise ValueError("F34-00 trace changed after verification")

    rows = []
    with threadpool_limits(limits=1):
        active_threadpool_info = [
            {
                key: item[key]
                for key in (
                    "internal_api",
                    "user_api",
                    "num_threads",
                    "prefix",
                    "version",
                    "threading_layer",
                    "architecture",
                )
                if key in item
            }
            for item in threadpool_info()
        ]
        budgets = {
            entry["num_threads"]
            for entry in active_threadpool_info
            if entry["user_api"] == "blas"
        }
        if budgets != {1}:
            raise RuntimeError(f"Expected one BLAS thread, observed {budgets}")
        for backend in FACTORIZATIONS:
            result, stats = instrument_backend(
                PronyWorkspace(333, 166, 4, backend),
                record.voltage,
                1 / FS,
            )
            expected = record.predictions[MODULES.index("prony")]
            same_mask = bool(np.array_equal(np.isfinite(result), np.isfinite(expected)))
            shared = np.isfinite(result) & np.isfinite(expected)
            stats.update(
                matching_mask=same_mask,
                common_finite=int(shared.sum()),
                max_drift_hz=(
                    float(np.max(np.abs(result[shared] - expected[shared])))
                    if shared.any()
                    else None
                ),
                matches=bool(
                    shared.any()
                    and same_mask
                    and np.allclose(
                        result[shared],
                        expected[shared],
                        atol=1e-8,
                        rtol=1e-10,
                    ),
                ),
            )
            rows.append(stats)
    summary = {
        "scope": "one verified F34-00 full trace; Python workspaces; one BLAS thread",
        "baseline_sha256": digest,
        "trace_sha256": record.trace_sha256,
        "historical_failure_count": failures,
        "runtime": runtime,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": __import__("scipy").__version__,
        "threadpool_info_at_one_thread": active_threadpool_info,
        "backends": rows,
        "limitations": [
            "These are Python workspace diagnostics, not P03 Numba timings.",
            "Allocation counts observe wrapped NumPy calls and returned LAPACK arrays; hidden native scratch is not visible.",
            "Hankel logical bytes count payload assignments, not memory-bus traffic.",
            "Fill calibration is separate and is not subtracted from solver wall time.",
            "Only F34-00 and this machine/runtime are measured.",
        ],
    }
    (out / "instrumentation.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
    (out / "counterexamples.json").write_text(
        json.dumps(counterexamples(), indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )
    print(
        json.dumps(
            {
                "output": str(out),
                "backends": [
                    {
                        "name": x["factorization"],
                        "calls": x["update_count"],
                        "matches": x["matches"],
                    }
                    for x in rows
                ],
            },
            indent=2,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
