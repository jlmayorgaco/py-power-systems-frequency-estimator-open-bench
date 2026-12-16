"""Composition root for the versioned, paired IBR study."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
import platform
from typing import Any

import numpy as np

from openfreqbench import __version__
from openfreqbench.application.identity import digest
from openfreqbench.application.spec import ExperimentSpec
from openfreqbench.io.trace_store import DirectoryTraceStore, file_hash, new_directory
from openfreqbench.runners.ibr_parallel import run_native_ibr
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def _provenance(plan: ExperimentSpec, library: Path | None) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    files = [
        "estimators/common/base.py",
        "estimators/monophasic/f1_kalman/ekf_freq.py",
        "estimators/monophasic/f3_recursive/zero_crossing.py",
        "scenarios/g4/ibr_fault_v1.py",
        "runners/paired.py",
        "application/paired.py",
    ]
    if plan.engine == "native":
        files.extend(["adapters/native.py", "runners/ibr_parallel.py"])
    hashes = {name: file_hash(root / name) for name in files}
    if library is not None:
        hashes["native"] = file_hash(library)
    return {
        "version": __version__,
        "backend": "cpp-block-v1" if library else "python-sample",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "numpy": np.__version__,
        "code_sha256": digest(hashes),
        "components": hashes,
    }


def run_study(
    plan: ExperimentSpec,
    output: Path,
    *,
    library: Path | None = None,
    profiles: bool = False,
    on_evaluation: Callable[[str, int], None] | None = None,
) -> Path:
    """Execute once, persist every trial, and render only from the saved evidence."""
    from openfreqbench.reports.study import make_report

    profiler = None
    if profiles:
        from openfreqbench.profiling.run_manifest import RunProfile

        profiler = RunProfile()

    @contextmanager
    def observed(method: str, seed: int) -> Iterator[None]:
        with profiler.measure(method, seed) if profiler else nullcontext():
            yield
        if on_evaluation:
            on_evaluation(method, seed)

    measure = observed if profiler or on_evaluation else None
    scenario = IbrFaultV1.from_parameters(dict(plan.parameters))
    names = tuple(m.id for m in plan.methods)
    if plan.engine == "native":
        from openfreqbench.adapters.native import NativeBackend

        if library is None:
            raise ValueError("Missing native library")
        backend = NativeBackend(library)
        trials = run_native_ibr(
            scenario,
            backend,
            master_seed=plan.master_seed,
            n_runs=len(plan.seeds),
            workers=plan.workers,
            protocol=plan.protocol,
            method_names=names,
            measure=measure,
        )
    else:
        library = None
        trials = run_registered_pairs(
            scenario,
            names,
            measure=measure,
            master_seed=plan.master_seed,
            n_runs=len(plan.seeds),
            protocol=plan.protocol,
        )
    with new_directory(output) as stage:
        store = DirectoryTraceStore(stage / "evidence")
        store.save(plan, trials, _provenance(plan, library))
        make_report(store, stage / "report")
        if profiler is not None:
            profiler.save(stage, store.metadata())
    return output / "report" / "index.html"
