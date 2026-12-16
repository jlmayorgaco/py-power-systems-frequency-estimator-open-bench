"""Measure complete, numerically checked runs and separate persistence from rendering."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from benchmark_native import verify
import numpy as np
import psutil

from openfreqbench.adapters.native import NativeBackend
from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore, file_hash
from openfreqbench.reports.study import make_report
from openfreqbench.runners.ibr_parallel import run_native_ibr
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.runners.study import _provenance
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def run_arm(name, library, folder):
    start = perf_counter()
    workers = 4 if name == "cpp4" else 1
    native = name != "python"
    lib = library if native else None
    spec = load_recipe(
        DEFAULT,
        engine="native" if native else "python",
        library=lib,
        runs=8,
        workers=workers,
    )
    scenario = IbrFaultV1.from_parameters(dict(spec.parameters))
    names = tuple(m.id for m in spec.methods)
    kw = {
        "master_seed": spec.master_seed,
        "n_runs": len(spec.seeds),
        "protocol": spec.protocol,
    }
    if native:
        backend = NativeBackend(lib)
        trials = run_native_ibr(
            scenario,
            backend,
            method_names=names,
            workers=workers,
            **kw,
        )
    else:
        trials = run_registered_pairs(scenario, names, **kw)
    ready = perf_counter()
    samples = list(trials)
    computed = perf_counter()
    store = DirectoryTraceStore(folder / "evidence")
    store.save(spec, iter(samples), _provenance(spec, lib))
    stored = perf_counter()
    make_report(store, folder / "report")
    end = perf_counter()
    memory = psutil.Process().memory_info()
    peak = getattr(memory, "peak_wset", None)
    return {
        "setup_s": ready - start,
        "simulation_s": computed - ready,
        "persist_s": stored - computed,
        "report_s": end - stored,
        "total_s": end - start,
        "peak_rss_bytes": peak,
    }, list(store.read())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    names = ["python", "cpp1", "cpp4"]
    rows = []
    checks = []
    for iteration in range(7):
        batches = {}
        for name in names[iteration % 3 :] + names[: iteration % 3]:
            with TemporaryDirectory() as work:
                row, batches[name] = run_arm(name, args.library, Path(work))
                rows.append({"arm": name, "iteration": iteration, **row})
                print(iteration, name, round(row["total_s"], 4), flush=True)
        for key in names[1:]:
            checks.append(verify(batches["python"], batches[key]))
    summary = {}
    for name in names:
        selected = [row for row in rows if row["arm"] == name and row["iteration"]]
        summary[name] = {
            k: median(r[k] for r in selected) for k in selected[0] if k.endswith("_s")
        }
    report = {
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "library_sha256": file_hash(args.library),
        "recipe_sha256": file_hash(DEFAULT),
        "rows": rows,
        "parity": checks,
        "medians": summary,
    }
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)


if __name__ == "__main__":
    main()
