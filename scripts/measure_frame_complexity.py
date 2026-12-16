"""Measure frame control scaling, preserve timings and render a repeatable PDF."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np

from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.estimators.frame_spectral import FFTPeakEstimator, GoertzelEstimator
from openfreqbench.io.trace_store import new_directory
from openfreqbench.profiling.complexity_cv import cross_validate_complexity
from openfreqbench.profiling.complexity_registry import complexity_appendix
from openfreqbench.profiling.run_manifest import git_state
from openfreqbench.profiling.sysprobe import machine_profile
from openfreqbench.reports.complexity_report import (
    build_complexity_section,
    export_complexity_pdf,
)

CONTROLS = (FFTPeakEstimator, GoertzelEstimator)


def measure(output: Path, *, repetitions: int = 15) -> None:
    if repetitions < 3:
        raise ValueError("Use three or more repetitions")
    sizes = [256, 384, 512, 768, 1024, 1536, 2048, 3072, 4096]
    samples = {cls.__name__: [] for cls in CONTROLS}
    rng = np.random.default_rng(345)
    for size in rng.permutation(sizes):
        n = int(size)
        t = np.arange(n) / 2400
        frame = PMU_Input(float(t[-1] / 2), tuple(np.sin(2 * np.pi * 60 * t)))
        methods = [cls() for cls in CONTROLS]
        for method in methods:
            method.configure(fs_hz=2400, window_size=n)
            method.update(frame)
        for rep in range(repetitions):
            for method in methods[:: (-1 if rep % 2 else 1)]:
                before = perf_counter_ns()
                method.update(frame)
                elapsed = perf_counter_ns() - before
                samples[type(method).__name__].append([n, rep, elapsed])
    profiles = {
        name: (sizes, [median(dt for n, _, dt in rows if n == size) for size in sizes])
        for name, rows in samples.items()
    }
    section = build_complexity_section(profiles, source="measured")
    cv = {
        name: cross_validate_complexity(
            x,
            y,
            estimator=name,
            source="measured",
        ).as_dict()
        for name, (x, y) in profiles.items()
    }
    build = datetime.now(timezone.utc).replace(microsecond=0)
    state = git_state(Path(__file__).resolve().parents[1])
    record = {
        "source": "measured",
        "unit": "ns",
        "fs_hz": 2400,
        "tone_hz": 60,
        "order_seed": 345,
        "columns": ["window_size", "repetition", "wall_ns"],
        "samples": samples,
        "profiles": profiles,
        "build_time": build.isoformat(),
        "git": state,
        "machine": machine_profile(),
        "fit": {name: fit.as_dict() for name, fit in section.fits.items()},
        "validation": cv,
    }
    with new_directory(output) as stage:
        import pyarrow as pa
        import pyarrow.parquet as pq

        table = pa.Table.from_pylist(
            [row.as_dict() for row in section.classifications.values()],
        )
        pq.write_table(
            table.replace_schema_metadata(
                {
                    b"schema_version": b"ofb-complexity-v1",
                    b"source": b"measured",
                    b"interpretation": b"heuristic, machine-specific",
                },
            ),
            stage / "summary.parquet",
        )
        (stage / "calibration.json").write_text(
            json.dumps(record, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        (stage / "methods.md").write_text(
            "# Frame controls\n\n" + complexity_appendix(CONTROLS) + "\n",
            encoding="utf-8",
        )
        export_complexity_pdf(
            section,
            stage / "report.pdf",
            git_sha=state["sha"] if state else None,
            build_time=build,
        )
        section.plot.savefig(stage / "timing.png", dpi=150)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=15)
    args = parser.parse_args()
    measure(args.output, repetitions=args.repetitions)
