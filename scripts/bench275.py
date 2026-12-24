"""Paired Prony factorization and worker benchmark on verified #209 inputs.

The benchmark is descriptive. It does not change the production default.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import pickle
import platform
import statistics
import time

import numpy as np
from scripts.instrument275 import instrument_backend
from scripts.prony275 import FACTORIZATIONS, PronyWorkspace
from threadpoolctl import threadpool_info, threadpool_limits

from openfreqbench.application.panel_protocol import MODULES, checkpoint_id, fingerprint
from openfreqbench.application.panel_signals import array_hash
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)

WINDOW = 333
FIRST_END = 339
STRIDE = 10
CASES = (("F34", 0), ("H01", 0), ("H02", 0), ("N03", 14), ("N03", 47))
TIMED_CASES = {("F34", 0): 64}


def ends(length: int) -> range:
    """P03's causal cadence: first 333-sample frame ends at index 339."""
    return range(FIRST_END, length, STRIDE)


def stream(
    voltage: np.ndarray,
    factorization: str,
    copy_frames: bool = False,
    reuse_workspace: bool = True,
    update_limit: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Return held frequency/amplitude output exactly on the P03 update cadence."""
    if voltage.ndim != 1:
        raise ValueError("Expected one real single-phase trace")
    workspace = (
        PronyWorkspace(WINDOW, 166, 4, factorization=factorization)
        if reuse_workspace
        else None
    )
    hz = np.full(voltage.shape, np.nan)
    amplitude = np.zeros(voltage.shape)
    current_hz, current_amp = np.nan, 0.0
    updates = ends(len(voltage))
    if update_limit is not None:
        updates = range(
            FIRST_END,
            min(len(voltage), FIRST_END + update_limit * STRIDE),
            STRIDE,
        )
    for end in updates:
        frame = voltage[end - WINDOW + 1 : end + 1]
        if copy_frames:
            frame = frame.copy(order="C")
        current_workspace = workspace or PronyWorkspace(
            WINDOW,
            166,
            4,
            factorization=factorization,
        )
        current_hz, current_amp = current_workspace.solve(frame, 1e-4)
        stop = min(end + STRIDE, len(voltage))
        hz[end:stop] = current_hz
        amplitude[end:stop] = current_amp
    return hz, amplitude


def equivalent(
    reference: tuple[np.ndarray, np.ndarray],
    candidate: tuple[np.ndarray, np.ndarray],
) -> dict:
    """Compare masks first, then finite values; never hide a changed invalid frame."""
    ah, aa = reference
    bh, ba = candidate
    if (
        ah.shape != bh.shape
        or aa.shape != ba.shape
        or ah.shape != aa.shape
        or bh.shape != ba.shape
    ):
        return {"matches": False, "reason": "shape"}
    if any(np.isinf(value).any() for value in (ah, bh, aa, ba)):
        return {"matches": False, "reason": "infinite values"}
    masks = bool(np.array_equal(np.isfinite(ah), np.isfinite(bh)))
    amp_masks = bool(np.array_equal(np.isfinite(aa), np.isfinite(ba)))
    common = np.isfinite(ah) & np.isfinite(bh)
    amp_common = np.isfinite(aa) & np.isfinite(ba)
    drift_hz = float(np.max(np.abs(ah[common] - bh[common]))) if common.any() else None
    drift_amp = (
        float(np.max(np.abs(aa[amp_common] - ba[amp_common])))
        if amp_common.any()
        else None
    )
    matches = masks and amp_masks and common.any() and amp_common.any()
    if matches:
        matches = bool(np.allclose(ah[common], bh[common], atol=1e-8, rtol=1e-10))
        matches = matches and bool(
            np.allclose(aa[amp_common], ba[amp_common], atol=1e-8, rtol=1e-10),
        )
    return {
        "matches": bool(matches),
        "matching_frequency_mask": masks,
        "matching_amplitude_mask": amp_masks,
        "finite_frequency": int(common.sum()),
        "max_frequency_drift_hz": drift_hz,
        "max_amplitude_drift": drift_amp,
    }


def frequency_equivalent(reference: np.ndarray, candidate: np.ndarray) -> dict:
    if reference.shape != candidate.shape:
        return {"matches": False, "reason": "shape"}
    if np.isinf(reference).any() or np.isinf(candidate).any():
        return {"matches": False, "reason": "infinite values"}
    mask = bool(np.array_equal(np.isfinite(reference), np.isfinite(candidate)))
    common = np.isfinite(reference) & np.isfinite(candidate)
    drift = (
        float(np.max(np.abs(reference[common] - candidate[common])))
        if common.any()
        else None
    )
    matches = (
        mask
        and common.any()
        and bool(
            np.allclose(reference[common], candidate[common], atol=1e-8, rtol=1e-10),
        )
    )
    return {
        "matches": bool(matches),
        "matching_mask": mask,
        "finite": int(common.sum()),
        "outside_tolerance": int(
            np.count_nonzero(
                ~np.isclose(
                    candidate,
                    reference,
                    atol=1e-8,
                    rtol=1e-10,
                    equal_nan=True,
                ),
            ),
        ),
        "max_drift_hz": drift,
    }


def interleaved(repetitions: int, names: tuple[str, ...]) -> list[tuple[int, str]]:
    if repetitions < 1 or not names:
        raise ValueError("repetitions and names must be positive")
    order = []
    for rep in range(repetitions):
        rotated = names if rep % 2 == 0 else tuple(reversed(names))
        order.extend((rep, name) for name in rotated)
    return order


def summary(rows: list[dict]) -> dict:
    values = [row["seconds"] for row in rows]
    return {
        "n": len(values),
        "median_s": statistics.median(values),
        "min_s": min(values),
        "max_s": max(values),
    }


def _worker(job: tuple[np.ndarray, str, int]) -> dict:
    voltage, factorization, threads = job
    with threadpool_limits(limits=threads):
        observed = sorted(
            {
                int(item["num_threads"])
                for item in threadpool_info()
                if item.get("user_api") == "blas"
            },
        )
        if observed != [threads]:
            raise RuntimeError(
                f"BLAS thread budget mismatch: requested {threads}, observed {observed}",
            )
        start = time.perf_counter()
        frequency, diagnostics = instrument_backend(
            PronyWorkspace(WINDOW, 166, 4, factorization),
            voltage,
            1e-4,
            calibrate=False,
        )
        elapsed = time.perf_counter() - start
    return {
        "seconds": elapsed,
        "pid": os.getpid(),
        "compute_started_at": start,
        "frequency": frequency,
        "diagnostics": {
            "solver_calls": {k: v["calls"] for k, v in diagnostics["linalg"].items()},
            "hankel_logical_write_bytes": diagnostics["hankel_logical_write_bytes"],
            "copy_bytes": sum(
                v["logical_bytes"] for v in diagnostics["copies_by_shape"].values()
            ),
        },
        "effective_blas_threads": observed,
        "output_sha256": hashlib.sha256(
            frequency.tobytes(),
        ).hexdigest(),
    }


def serialization(rows):
    """Standalone pickle cost estimate. IPC itself remains in pool wall times."""
    start = time.perf_counter()
    payloads = [pickle.dumps(row, protocol=pickle.HIGHEST_PROTOCOL) for row in rows]
    encoded = time.perf_counter()
    for payload in payloads:
        pickle.loads(payload)
    return {
        "encode_s": encoded - start,
        "decode_s": time.perf_counter() - encoded,
        "bytes": sum(map(len, payloads)),
    }


def worker_round(voltage, reference, factorization, workers, threads):
    """Time full traces, with one simultaneous job per requested process."""
    jobs = [(voltage, factorization, threads)] * workers
    pool_start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        cold = list(pool.map(_worker, jobs))
        cold_wall = time.perf_counter() - pool_start
        start = time.perf_counter()
        warm = list(pool.map(_worker, jobs))
        warm_wall = time.perf_counter() - start
    pool_wall = time.perf_counter() - pool_start
    trials = cold + warm
    return {
        "pool_lifetime_wall_seconds": pool_wall,
        "first_compute_delay_s": min(r["compute_started_at"] for r in cold)
        - pool_start,
        "cold_wall_seconds": cold_wall,
        "warm_wall_seconds": warm_wall,
        "cold_diagnostics": [r["diagnostics"] for r in cold],
        "warm_diagnostics": [r["diagnostics"] for r in warm],
        "workers": workers,
        "threads_per_worker": threads,
        "effective_blas_threads": [r["effective_blas_threads"] for r in trials],
        "cold_worker_seconds": [r["seconds"] for r in cold],
        "warm_worker_seconds": [r["seconds"] for r in warm],
        "cold_pids": [r["pid"] for r in cold],
        "warm_pids": [r["pid"] for r in warm],
        "all_workers_active_both_rounds": all(
            len({r["pid"] for r in batch}) == workers for batch in (cold, warm)
        ),
        "job_pickle_per_round": serialization(jobs),
        "result_pickle_both_rounds": serialization(trials),
        "repeatable": len({r["output_sha256"] for r in trials}) == 1,
        "verified_209_equivalence": [
            frequency_equivalent(reference, r["frequency"]) for r in trials
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline",
        type=Path,
        required=True,
        help="Verified #209 run directory",
    )
    parser.add_argument(
        "--expected-sha256",
        required=True,
        help="External verified_inventory digest",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New JSON result path",
    )
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.repetitions < 5:
        parser.error("#275 requires at least five paired timing repetitions")
    baseline = args.baseline.resolve()
    digest, failures, hashes = verified_inventory(baseline, args.expected_sha256)
    # Make spawned workers inherit a deterministic one-thread default. Two-thread
    # trials are applied and checked with threadpoolctl after native libs load.
    for key in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[key] = "1"
    profile = read_plan(baseline)
    runtime = read_runtime(baseline)
    if fingerprint([fingerprint(profile), runtime, hashes]) != digest:
        raise ValueError("Changed benchmark inventory")
    identity = checkpoint_id(fingerprint(profile), runtime)
    loaded = {}
    records = {}
    for case, block in CASES:
        record = read_record(baseline, case, block, identity)
        inventory_hash = hashes[f"{case}-{block:02}"]
        if record.trace_sha256 != inventory_hash:
            raise ValueError(
                f"Trace is not linked to verified inventory: {case}-{block:02}",
            )
        if array_hash(record.voltage) != record.input_sha256:
            raise ValueError(f"Independent input hash mismatch for {case}-{block:02}")
        loaded[(case, block)] = record.voltage
        records[(case, block)] = record

    results = {
        "scope": "#275 diagnostic kernel: five full-trace equivalence audits; 64 F34 updates per timed comparison; no production promotion",
        "verified_inventory_sha256": digest,
        "historical_failures": failures,
        "baseline_revision": profile["revision"],
        "checkpoint_identity": identity,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "blas_libraries": [
            {k: v for k, v in entry.items() if k != "filepath"}
            for entry in threadpool_info()
            if entry.get("user_api") == "blas"
        ],
        "window": WINDOW,
        "first_end_index": FIRST_END,
        "stride": STRIDE,
        "factorizations": list(FACTORIZATIONS),
        "cases": {},
        "worker_scope": "F34 complete, instrumentation included, pickle probe separate, reuse inside each trace only",
        "worker_trials": [],
    }
    for key, voltage in loaded.items():
        case_name = f"{key[0]}-{key[1]:02}"
        # Numerical equivalence is a separate pass outside timed measurements.
        old_prony = records[key].predictions[MODULES.index("prony")]
        result = {
            "input_sha256": records[key].input_sha256,
            "checkpoint_file_sha256": records[key].trace_sha256,
            "shape": list(voltage.shape),
            "checkpoint_failures": list(records[key].failures),
            "timings": [],
        }
        with threadpool_limits(limits=1):
            audit_outputs = {name: stream(voltage, name) for name in FACTORIZATIONS}
        result["full_trace_equivalence_blas_1"] = {
            "to_svd": {
                name: equivalent(audit_outputs["svd"], audit_outputs[name])
                for name in FACTORIZATIONS
            },
            "to_verified_209_prony": {
                name: frequency_equivalent(old_prony, audit_outputs[name][0])
                for name in FACTORIZATIONS
            },
        }
        if key not in TIMED_CASES:
            results["cases"][case_name] = result
            continue
        update_limit = TIMED_CASES[key]
        stop = min(len(voltage), FIRST_END + update_limit * STRIDE)
        old_prony_timed = old_prony[:stop]
        for threads in (1, 2):
            with threadpool_limits(limits=threads):
                effective = sorted(
                    {
                        int(item["num_threads"])
                        for item in threadpool_info()
                        if item.get("user_api") == "blas"
                    },
                )
                if effective != [threads]:
                    raise RuntimeError(
                        f"BLAS thread budget mismatch: requested {threads}, observed {effective}",
                    )
                outputs = {
                    name: stream(voltage, name, update_limit=update_limit)
                    for name in FACTORIZATIONS
                }
                result.setdefault("timed_equivalence_to_verified_209", {})[
                    str(threads)
                ] = {
                    name: frequency_equivalent(old_prony_timed, outputs[name][0][:stop])
                    for name in FACTORIZATIONS
                }
                variants = tuple(
                    (name, workspace_mode)
                    for name in FACTORIZATIONS
                    for workspace_mode in ("reuse", "per_frame")
                )
                for rep, first_layout in interleaved(
                    args.repetitions,
                    ("view", "copy"),
                )[::2]:
                    ordered = (
                        variants[rep % len(variants) :]
                        + variants[: rep % len(variants)]
                    )
                    if rep % 2:
                        ordered = tuple(reversed(ordered))
                    for name, workspace_mode in ordered:
                        layouts = (
                            ("view", "copy")
                            if first_layout == "view"
                            else ("copy", "view")
                        )
                        for layout in layouts:
                            start = time.perf_counter()
                            timed_output = stream(
                                voltage,
                                name,
                                copy_frames=(layout == "copy"),
                                reuse_workspace=(workspace_mode == "reuse"),
                                update_limit=update_limit,
                            )
                            elapsed = time.perf_counter() - start
                            result["timings"].append(
                                {
                                    "repetition": rep,
                                    "factorization": name,
                                    "layout": layout,
                                    "blas_threads": threads,
                                    "workspace": workspace_mode,
                                    "updates": update_limit,
                                    "effective_blas_threads": effective,
                                    "seconds": elapsed,
                                    "matches_same_variant": equivalent(
                                        outputs[name],
                                        timed_output,
                                    )["matches"],
                                    "verified_209_equivalence": frequency_equivalent(
                                        old_prony_timed,
                                        timed_output[0][:stop],
                                    ),
                                },
                            )
        result["summary_s"] = {
            f"{solver}/{layout}/{workspace}/{threads}": summary(
                [
                    row
                    for row in result["timings"]
                    if (
                        row["factorization"],
                        row["layout"],
                        row["workspace"],
                        row["blas_threads"],
                    )
                    == (solver, layout, workspace, threads)
                ],
            )
            for solver in FACTORIZATIONS
            for layout in ("view", "copy")
            for workspace in ("reuse", "per_frame")
            for threads in (1, 2)
        }
        results["cases"][case_name] = result
    # Include startup, serialization, and result-transfer costs at 1 and 2 workers.
    voltage = loaded[("F34", 0)]
    for threads in (1, 2):
        for factorization in FACTORIZATIONS:
            for workers in (1, 2):
                report = worker_round(
                    voltage,
                    records[("F34", 0)].predictions[MODULES.index("prony")],
                    factorization,
                    workers,
                    threads,
                )
                results["worker_trials"].append(
                    {"factorization": factorization, **report},
                )
                print(
                    f"Finished {factorization} with {workers} processes / {threads} BLAS threads",
                    flush=True,
                )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8", newline="\n") as stream_file:
        json.dump(results, stream_file, indent=2, allow_nan=False)
        stream_file.write("\n")


if __name__ == "__main__":
    main()
