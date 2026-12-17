"""Paired fixed-grid engineering screens with no fitted time correction."""

from __future__ import annotations

import csv
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench import __version__
from openfreqbench.application.identity import array_id, digest
from openfreqbench.application.matrix import DEFAULT_WEIGHTS, Row, _predict, _selection
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.trace_store import file_hash, new_directory, write_json
from openfreqbench.metrics.iec_2018 import EDITION, SCHEMA, Profile, error_screen
from openfreqbench.scenarios.iec_2018 import Signal, signal

DEFAULT_METHODS = ("DynamicPhasor", "TFT", "ZeroCrossing")
CASES = ("low", "nominal", "high", "rising", "falling")


def measure(profile: Profile, case: Signal, method: str, writer: Any) -> Row:
    indices = case.reports
    rocof = np.full(case.voltage.shape, np.nan)
    try:
        row, freq = _predict(
            method,
            case.time,
            case.voltage,
            case.fs_hz,
            profile.nominal_hz,
            DEFAULT_WEIGHTS,
            rocof=rocof,
        )
    except Exception as exc:
        # Never assign partial credit to a crashed method or leak local paths.
        row = {"method": method, "reason": type(exc).__name__, "status": "method_error"}
        freq = np.full_like(case.voltage, np.nan)
        rocof.fill(np.nan)
    fe_limit, rfe_limit = profile.limits(bool(case.slope))
    truth = case.frequency[indices]
    row["fe_mhz"] = error_screen(freq[indices], truth, limit=fe_limit, scale=1000)
    row["rfe_hz_s"] = error_screen(
        rocof[indices],
        np.full_like(truth, case.slope),
        limit=rfe_limit,
    )
    row["status"] = row.get("status", "unavailable" if row["reason"] else "evaluated")
    for i in indices:
        writer.writerow(
            [
                profile.nominal_hz,
                profile.pmu_class,
                case.name,
                method,
                i,
                case.time[i],
                case.frequency[i],
                case.slope,
                freq[i] if np.isfinite(freq[i]) else "",
                rocof[i] if np.isfinite(rocof[i]) else "",
            ],
        )
    return row


def screen(
    output: Path,
    methods: list[str],
    nominal: int | None = None,
    pmu_class: str | None = None,
) -> Row:
    names = _selection(methods or list(DEFAULT_METHODS), EstimatorRegistry.list_names())
    profiles = [
        Profile(f0, cls)
        for f0, cls in product(
            [nominal] if nominal is not None else [50, 60],
            [pmu_class] if pmu_class is not None else ["P", "M"],
        )
    ]
    results = []
    with new_directory(output) as stage, threadpool_limits(limits=1):
        frames = stage / "reports.csv"
        with frames.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                [
                    "nominal_hz",
                    "class",
                    "case",
                    "method",
                    "sample",
                    "time_s",
                    "reference_hz",
                    "reference_hz_s",
                    "estimate_hz",
                    "estimate_hz_s",
                ],
            )
            for profile, name in product(profiles, CASES):
                case = signal(profile, name)
                results.append(
                    dict(
                        nominal_hz=profile.nominal_hz,
                        pmu_class=profile.pmu_class,
                        reporting_fps=profile.nominal_hz,
                        sample_rate_hz=case.fs_hz,
                        case=name,
                        slope_hz_s=case.slope,
                        exclusion_frames_each_end=case.edge_frames,
                        first_report_s=float(case.time[case.reports[0]]),
                        last_report_s=float(case.time[case.reports[-1]]),
                        input_sha256=digest(
                            [array_id(case.time), array_id(case.voltage)],
                        ),
                        reference_sha256=array_id(case.frequency),
                        schedule_sha256=array_id(case.reports),
                        methods=[
                            measure(profile, case, method, writer) for method in names
                        ],
                    ),
                )
        summary = dict(
            schema=SCHEMA,
            standard=EDITION,
            package_version=__version__,
            scope="Phase A, latest causal output at report time, held values included. No TVE, clock or hardware qualification. No PMU conformity verdict.",
            tables=[3, 6, 7],
            reports_sha256=file_hash(frames),
            cases=results,
        )
        write_json(stage / "summary.json", summary)
    return summary
