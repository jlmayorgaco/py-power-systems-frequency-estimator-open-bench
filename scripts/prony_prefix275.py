"""Opt-in #209 replay grouped by exact pre-event bytes, using the original P03 kernels.

Grouping changes only scheduling. Existing per-process snapshots are reused by
the unmodified panel runner. No estimates are passed from one block to another.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import time

import numpy as np
from scripts import profile232_production as profiler

from openfreqbench.application.panel_protocol import (
    MODULES,
    checkpoint_id,
    file_sha,
    fingerprint,
    plan,
)
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, EVENT, generate
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)
from openfreqbench.runners import panel


def schedule(block, cases, generator=generate):
    """Cluster by identical float64 bytes, leaving short histories unshared."""
    groups = {}
    for name in cases:
        t, voltage, _, _ = generator(name, block)
        if (
            voltage.ndim != 1
            or t.shape != voltage.shape
            or voltage.dtype != np.float64
            or t.dtype != np.float64
            or not np.isfinite(voltage).all()
            or not np.isfinite(t).all()
        ):
            raise ValueError("Expected a single float64 observation and matching times")
        key = (
            (t[:EVENT].tobytes(), voltage[:EVENT].tobytes()) if len(t) == 8001 else name
        )
        groups.setdefault(key, []).append(name)
    return [name for group in groups.values() for name in group]


def execute_block(job, before_case=None):
    folder, block, identity, cases = job
    panel._prefix.clear()
    start = time.perf_counter()
    ordered = schedule(block, cases)
    planning = time.perf_counter() - start
    results = []
    for name in ordered:
        if before_case is not None:
            before_case(name)
        results.append(profiler.execute((folder, block, name, identity)))
    return block, planning, results


def validate_pair(before, after):
    if (
        before.case != after.case
        or before.block != after.block
        or before.phase != after.phase
        or not np.array_equal(before.time, after.time)
        or not np.array_equal(before.reference, after.reference)
        or not np.array_equal(before.voltage, after.voltage)
        or before.input_sha256 != after.input_sha256
        or before.failures != after.failures
    ):
        raise ValueError("Input or failure code changed")
    left, right = before.predictions, after.predictions
    if np.isinf(left).any() or np.isinf(right).any():
        raise ValueError("Unexpected infinite predictions")
    if left.shape != right.shape or not np.array_equal(
        np.isfinite(left),
        np.isfinite(right),
    ):
        raise ValueError("Dimension or validity mask changed")
    if not np.allclose(right, left, rtol=1e-10, atol=1e-8, equal_nan=True):
        raise ValueError("Predictions outside the frozen tolerances")
    ok = np.isfinite(left)
    index = MODULES.index("prony")
    return {
        "max_error_hz": float(np.max(np.abs(left[ok] - right[ok]), initial=0)),
        "prony_identical": bool(
            np.array_equal(left[index], right[index], equal_nan=True),
        ),
        "prony_valid": int(ok[index].sum()),
    }


def write(path, data):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(json.dumps(data, indent=2, allow_nan=False) + "\n")


def run(args):
    start = time.perf_counter()
    out = args.output.resolve()
    out.mkdir(exist_ok=False, parents=True)
    base = args.baseline.resolve()
    digest, failures, hashes = verified_inventory(base, args.expected_sha256)
    profile = read_plan(base)
    old_runtime = read_runtime(base)
    if fingerprint([fingerprint(profile), old_runtime, hashes]) != digest:
        raise ValueError("Baseline metadata changed after verification")
    old_id = checkpoint_id(fingerprint(profile), old_runtime)
    runtime = panel.environment()
    from numba import config

    if config.DISABLE_JIT:
        raise ValueError("Production replay requires Numba JIT")
    runtime["adapter_sha256"] = fingerprint(
        [
            Path(panel.__file__).read_text(encoding="utf8"),
            Path(generate.__code__.co_filename).read_text(encoding="utf8"),
        ],
    )
    if runtime != old_runtime:
        raise ValueError(
            "Replay requires the same reference adapter and numerical runtime",
        )
    library = getattr(args, "panel_library", None)
    initializer = profiler.initialize
    backend_args = ()
    worker = execute_block
    subspace = getattr(args, "subspace", False)
    portable = getattr(args, "portable_subspace", None)
    if portable and (library is None or subspace):
        raise ValueError("Use --portable-subspace with --panel-library only")
    if subspace and library is None:
        raise ValueError("The #244 comparison requires the #233 panel library")
    if library is not None:
        from scripts import panel_backend233 as adapter

        if subspace:
            from scripts import subspace_backend244 as adapter

            worker = adapter.execute_block
        if portable:
            from scripts import subspace337 as adapter

            worker = adapter.execute_block
            backend = adapter.identity(library, portable)
        else:
            backend = adapter.identity(library)
        runtime["optional_backend"] = backend
        initializer = adapter.initialize
        backend_args = (str(library.resolve()), backend)
        if portable:
            backend_args += (str(portable.resolve()),)
    result_id = checkpoint_id(fingerprint(profile), runtime)
    blocks = list(range(BLOCKS)) if args.full else [0]
    cases = list(CONDITIONS)
    target = out / "campaign"
    (target / "traces").mkdir(parents=True)
    with TemporaryDirectory(prefix="ofb-275-") as folder:
        specs = panel.source(args.paper_repo.resolve(), Path(folder))
        if fingerprint(plan(specs)) != fingerprint(profile):
            raise ValueError("Unexpected baseline protocol")
        write(target / "plan.json", profile)
        write(target / "runtime.json", runtime)
        summary = dict(
            mode="full" if args.full else "one block",
            baseline_sha256=digest,
            source_hash=profile["source_hash"],
            historical_failures=failures,
            script_sha256=file_sha(Path(__file__)),
            protocol=fingerprint(profile),
            runtime=runtime,
            workers=args.workers,
            cpu=platform.processor(),
            logical_cpus=os.cpu_count(),
            setup_and_inventory_s=time.perf_counter() - start,
        )
        write(out / "settings.json", summary)
        jobs = [(str(target), b, result_id, cases) for b in blocks]
        begin = time.perf_counter()
        rows = []
        planning = 0.0
        with ProcessPoolExecutor(
            args.workers,
            initializer=initializer,
            initargs=(folder, specs, *backend_args),
        ) as pool:
            futures = [pool.submit(worker, job) for job in jobs]
            with (out / "progress.jsonl").open("x", encoding="utf8") as progress:
                for future in as_completed(futures):
                    b, overhead, part = future.result()
                    rows.extend(part)
                    planning += overhead
                    progress.write(
                        json.dumps(
                            {
                                "block": b,
                                "elapsed_s": time.perf_counter() - begin,
                                "records": len(rows),
                            },
                        )
                        + "\n",
                    )
                    progress.flush()
                    print(f"Completed block {b}, {len(rows)} records", flush=True)
        summary.update(
            pool_wall_s=time.perf_counter() - begin,
            records=len(rows),
            worker_planning_s=planning,
        )
        profiler.export_timings(out / "timings.csv", rows)
        summary["timings_sha256"] = file_sha(out / "timings.csv")
        summary["prony_worker_s"] = sum(
            row["stages"]["prediction_prony"] for row in rows
        )
        summary["worker_s"] = sum(row["seconds"] for row in rows)
    if subspace or portable:
        summary["update_files"] = {
            str(b): file_sha(out / f"updates-{b:02}.json") for b in blocks
        }
    begin = time.perf_counter()
    audits = []
    compared = {}
    for block in blocks:
        for case in cases:
            key = f"{case}-{block:02}"
            before = read_record(base, case, block, old_id)
            if before.trace_sha256 != hashes[key]:
                raise ValueError(f"Changed checkpoint {key}")
            after = read_record(target, case, block, result_id)
            compared[key] = after.trace_sha256
            try:
                audits.append({"name": key, **validate_pair(before, after)})
            except ValueError as exc:
                raise ValueError(f"{key} failed parity: {exc}") from exc
    write(out / "audit.json", audits)
    if args.full:
        result, new_failures, current = verified_inventory(target)
        if current != compared:
            raise ValueError("Candidate changed after comparison")
        if new_failures != failures:
            raise ValueError("Different failure count")
        summary["result_sha256"] = result
    summary.update(
        validation_s=time.perf_counter() - begin,
        prony_identical=sum(r["prony_identical"] for r in audits),
        max_error_hz=max(r["max_error_hz"] for r in audits),
        valid_prony_samples=sum(r["prony_valid"] for r in audits),
        total_s=time.perf_counter() - start,
    )
    write(out / "summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=4)
    parser.add_argument("--full", action="store_true")
    parser.add_argument(
        "--panel-library",
        type=Path,
        help="Opt in to trusted C++ IpDFT and TFT kernels (#233)",
    )
    parser.add_argument(
        "--subspace",
        action="store_true",
        help="Use guarded Prony, ESPRIT and Koopman solvers with --panel-library (#244)",
    )
    parser.add_argument(
        "--portable-subspace",
        type=Path,
        help="Trusted C++ library for the three P03 subspace estimators (#337)",
    )
    run(parser.parse_args())
