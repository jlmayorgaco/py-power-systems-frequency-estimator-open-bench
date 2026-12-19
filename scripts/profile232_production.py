"""Instrument the real paired-panel runner without changing its estimators.

Run from the repository root. Full mode writes a production-shaped campaign.
Diagnostic profiling is separate from unprofiled wall timings.
"""

from __future__ import annotations

# ruff: noqa: E402  # Set native thread limits before numerical imports.
import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager, suppress
import cProfile
import csv
import json
import os
from pathlib import Path
import pstats
from tempfile import TemporaryDirectory
import time

# Set before numerical imports, including in spawned workers.
for _name in (
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OMP_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[_name] = "1"

import numpy as np
import psutil
from scripts import profile232

from openfreqbench.application.panel_protocol import checkpoint_id, fingerprint, plan
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS
from openfreqbench.io.panel import read_plan, read_record, read_runtime
from openfreqbench.runners import panel

_stages: dict[str, float] = {}
_init_s = 0.0


@contextmanager
def timed(name):
    start = time.perf_counter()
    try:
        yield
    finally:
        _stages[name] = _stages.get(name, 0.0) + time.perf_counter() - start


def wrap(module, attr, label):
    original = getattr(module, attr)

    def measured(*args, **kwargs):
        with timed(label(*args, **kwargs) if callable(label) else label):
            return original(*args, **kwargs)

    setattr(module, attr, measured)


def initialize(folder, specs):
    global _init_s
    start = time.perf_counter()
    panel._init(folder, specs)
    _init_s = time.perf_counter() - start
    wrap(panel, "generate", "input_generation")
    wrap(panel, "_predict", lambda i, *a, **k: "prediction_" + panel.MODULES[i])
    wrap(panel.np, "savez", "npz_write")
    wrap(panel, "file_sha", "checkpoint_hash")


def execute(job):
    global _init_s
    _stages.clear()
    start = time.perf_counter()
    name = panel._run(job)
    elapsed = time.perf_counter() - start
    result = dict(
        name=name,
        seconds=elapsed,
        stages=dict(_stages),
        init_seconds=_init_s,
        pid=os.getpid(),
    )
    _init_s = 0.0
    result["other_seconds"] = elapsed - sum(_stages.values())
    return result


def named_calls(entries):
    """Report inclusive times per named call. Entries may overlap by nesting."""
    groups = {"solver": [], "compilation": []}
    solver_names = {
        "solve",
        "eig",
        "eigh",
        "eigvals",
        "eigvalsh",
        "svd",
        "svdvals",
        "lstsq",
        "pinv",
        "cholesky",
        "inv",
        "qr",
        "expm",
    }
    for (filename, _line, name), (
        primitive,
        calls,
        _self,
        cumulative,
        _callers,
    ) in entries.items():
        path = filename.replace("\\", "/").lower()
        if ("linalg" in path and name in solver_names) or any(
            token in name.lower() for token in ("_umath_linalg", "lapack_lite")
        ):
            group = "solver"
        elif "/numba/" in path and name in {
            "compile",
            "_compile_core",
            "compile_extra",
        }:
            group = "compilation"
        else:
            continue
        groups[group].append(
            dict(
                function=Path(filename).name + ":" + name,
                calls=calls,
                primitive_calls=primitive,
                cumulative_seconds=cumulative,
            ),
        )
    return {
        group: sorted(rows, key=lambda row: row["cumulative_seconds"], reverse=True)[
            :15
        ]
        for group, rows in groups.items()
    }


def profile_execute(job):
    profiler = cProfile.Profile()
    profiler.enable()
    result = execute(job)
    profiler.disable()
    entries = pstats.Stats(profiler).stats
    # Exclusive time partitions avoid double counting nested calls. These are
    # approximate categories of Python/C call self time, not total solver/JIT cost.
    categories = dict(numba_compiler_self=0.0, linalg_self=0.0, other_self=0.0)
    for (filename, _line, name), (_cc, _nc, self_s, _cum, _callers) in entries.items():
        key = (filename + " " + name).lower().replace("\\", "/")
        if "/numba/" in key and any(
            s in key for s in ("compiler", "lowering", "typing", "dispatcher")
        ):
            category = "numba_compiler_self"
        elif any(
            s in key for s in ("linalg", "lapack", "blas", "gesv", "sgeev", "dgeev")
        ):
            category = "linalg_self"
        else:
            category = "other_self"
        categories[category] += self_s
    return dict(
        record=result,
        exclusive_profile_seconds=categories,
        inclusive_named_calls=named_calls(entries),
    )


def tree_rss():
    process = psutil.Process()
    total = 0
    for p in [process, *process.children(recursive=True)]:
        with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            total += p.memory_info().rss
    return total


def validate_record(folder, baseline, identity, case, block):
    old = read_record(baseline, case, block, identity)
    new_path = folder / "traces" / f"{case}-{block:02}.npz"
    with np.load(new_path, allow_pickle=False) as data:
        for key, expected in (
            ("time", old.time),
            ("voltage", old.voltage),
            ("reference", old.reference),
        ):
            np.testing.assert_array_equal(data[key], expected)
        prediction = data["predictions"]
        np.testing.assert_array_equal(
            np.isfinite(prediction),
            np.isfinite(old.predictions),
        )
        np.testing.assert_allclose(
            prediction,
            old.predictions,
            atol=1e-8,
            rtol=1e-10,
            equal_nan=True,
        )
        if tuple(data["failures"].tolist()) != old.failures:
            raise ValueError("Failure labels differ")
        finite = np.isfinite(prediction)
        return (
            float(np.max(np.abs(prediction[finite] - old.predictions[finite])))
            if finite.any()
            else None
        )


def run_pool(jobs, source, specs, workers, profiled=False, progress=None):
    start = time.perf_counter()
    peak = tree_rss()
    rows = []
    with ProcessPoolExecutor(
        workers,
        initializer=initialize,
        initargs=(str(source), specs),
    ) as pool:
        pending = {
            pool.submit(profile_execute if profiled else execute, job) for job in jobs
        }
        while pending:
            done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            peak = max(peak, tree_rss())
            for future in done:
                row = future.result()
                rows.append(row)
                if progress is not None:
                    with progress.open("a", encoding="utf8") as stream:
                        stream.write(json.dumps(row) + "\n")
                    if len(rows) % 45 == 0:
                        print(f"{len(rows)}/{len(jobs)} records complete", flush=True)
    return rows, time.perf_counter() - start, peak


def export_timings(path, rows):
    """Write per-record elapsed worker times, preserving overlapping stages."""
    fields = sorted({key for row in rows for key in row["stages"]})
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "name",
                "pid",
                "seconds",
                "init_seconds",
                "other_seconds",
                *fields,
            ],
        )
        writer.writeheader()
        for row in sorted(rows, key=lambda item: item["name"]):
            writer.writerow(
                {
                    **{
                        k: row[k]
                        for k in (
                            "name",
                            "pid",
                            "seconds",
                            "init_seconds",
                            "other_seconds",
                        )
                    },
                    **row["stages"],
                },
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", required=True, type=Path)
    parser.add_argument(
        "--baseline",
        required=True,
        type=Path,
        help="Verified #209 campaign",
    )
    parser.add_argument("--output", required=True, type=Path, help="New directory")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--full", action="store_true", help="Generate all 2700 records")
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Time the complete existing report",
    )
    parser.add_argument(
        "--diagnostic-only",
        action="store_true",
        help="Profile one fresh-process record only",
    )
    args = parser.parse_args()
    if not 1 <= args.workers <= 16:
        parser.error("workers must be in 1..16")
    args.output.mkdir(parents=True, exist_ok=False)
    out = args.output.resolve()
    baseline = args.baseline.resolve()
    baseline_id = checkpoint_id(
        fingerprint(read_plan(baseline)),
        read_runtime(baseline),
    )
    summary = dict(
        revision=profile232.card()["revision"],
        machine=profile232.card(),
        mode="full" if args.full else "sample",
        workers=args.workers,
    )
    with TemporaryDirectory(prefix="ofb-profile232-") as tmp:
        source = Path(tmp)
        start = time.perf_counter()
        specs = panel.source(args.paper_repo.resolve(), source)
        summary["source_extraction_seconds"] = time.perf_counter() - start
        contract = plan(specs)
        runtime = panel.environment()
        runtime["adapter_sha256"] = fingerprint(
            [
                Path(panel.__file__).read_text(encoding="utf-8"),
                Path(panel.generate.__code__.co_filename).read_text(encoding="utf-8"),
            ],
        )
        identity = checkpoint_id(fingerprint(contract), runtime)
        production = out / "campaign"
        (production / "traces").mkdir(parents=True)
        (production / "plan.json").write_text(
            json.dumps(contract, indent=2),
            encoding="utf8",
        )
        (production / "runtime.json").write_text(
            json.dumps(runtime, indent=2),
            encoding="utf8",
        )
        pairs = (
            [(c, b) for b in range(BLOCKS) for c in CONDITIONS]
            if args.full
            else [("F34", 0)]
        )
        jobs = [(str(production), b, c, identity) for c, b in pairs]
        # Separate fresh process and directory for diagnostic profiling.
        with TemporaryDirectory(prefix="ofb-diagnostic-") as diag:
            (Path(diag) / "traces").mkdir()
            diag_job = (diag, 0, "F34", identity)
            diag_rows, wall, peak = run_pool(
                [diag_job],
                source,
                specs,
                1,
                profiled=True,
            )
            summary["cold_diagnostic"] = dict(
                result=diag_rows[0],
                wall_seconds=wall,
                sampled_tree_rss=peak,
            )
        if args.diagnostic_only:
            (out / "summary.json").write_text(
                json.dumps(summary, indent=2),
                encoding="utf8",
            )
            print("Diagnostic complete", flush=True)
            return
        rows, wall, peak = run_pool(
            jobs,
            source,
            specs,
            args.workers,
            progress=out / "progress.jsonl",
        )
        summary.update(
            pool_wall_seconds=wall,
            sampled_tree_rss=peak,
            records=len(rows),
            records_per_second=len(rows) / wall,
        )
        (out / "records.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
        export_timings(out / "timings.csv", rows)
        start = time.perf_counter()
        errors, failures = [], []
        for c, b in pairs:
            try:
                errors.append(validate_record(production, baseline, baseline_id, c, b))
            except (AssertionError, ValueError, OSError, KeyError) as exc:
                failures.append(
                    dict(
                        case=c,
                        block=b,
                        error=type(exc).__name__,
                        detail=str(exc)[:1000],
                    ),
                )
        summary["validation_seconds"] = time.perf_counter() - start
        summary["validation_failures"] = failures
        summary["max_drift_hz"] = max(
            (x for x in errors if x is not None),
            default=None,
        )
        summary["stage_worker_seconds"] = {
            key: sum(r["stages"].get(key, 0.0) for r in rows)
            for key in sorted({k for r in rows for k in r["stages"]})
        }
        if args.replay:
            target = out / "report"
            target.mkdir()
            start = time.perf_counter()
            stages, result = profile232.replay(baseline, target)
            summary["report_wall_seconds"] = time.perf_counter() - start
            summary["report_stages_seconds"] = stages
            summary["report_summary"] = result
    # Cheap interleaved controls use production-shaped signals and assert parity.
    _, v, _, _ = profile232.generate("F34", 0)
    profile232.parity(profile232.scalar(v), profile232.block(v))
    profile232.check_reuse()
    controls = profile232.measure(
        dict(
            one_scalar=lambda: profile232.scalar(v),
            one_block=lambda: profile232.block(v),
            eight_reacquire=profile232.reacquire,
            eight_reuse=profile232.reuse_inputs,
        ),
        5,
    )
    (out / "controls.json").write_text(json.dumps(controls, indent=2), encoding="utf8")
    summary["control_summary"] = profile232.summary(controls)
    summary["bytes_written"] = sum(
        p.stat().st_size for p in out.rglob("*") if p.is_file()
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "mode",
                    "records",
                    "pool_wall_seconds",
                    "sampled_tree_rss",
                    "max_drift_hz",
                )
            },
        ),
        flush=True,
    )
    if summary["validation_failures"]:
        raise SystemExit("Validation differences retained in summary.json")


if __name__ == "__main__":
    main()
