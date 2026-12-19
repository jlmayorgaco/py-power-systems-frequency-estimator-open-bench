"""Produce and independently rescore a portable paired report from raw traces."""

from __future__ import annotations

from collections.abc import Iterator
import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.panel_analysis import (
    Row,
    summarize_case,
    summarize_effects,
)
from openfreqbench.application.panel_protocol import (
    checkpoint_id,
    file_sha,
    fingerprint,
)
from openfreqbench.application.panel_signals import (
    BLOCKS,
    CONDITIONS,
    PRIMARY,
    SEED,
    Array,
    _draws,
)
from openfreqbench.io.panel import (
    Record,
    check_inventory,
    read_plan,
    read_runtime,
    records,
)
from openfreqbench.io.trace_store import new_directory, write_json
from openfreqbench.metrics.panel import score
from openfreqbench.metrics.panel_timing import timing_rows


def _row(stream: Any, data: Row) -> None:
    if stream.tell() == 0:
        csv.writer(stream, lineterminator="\n").writerow(list(data))
    csv.writer(stream, lineterminator="\n").writerow(
        "" if isinstance(v, float) and not math.isfinite(v) else v
        for v in data.values()
    )


def _save(folder: Path, name: str, rows: list[Row]) -> None:
    with (folder / f"{name}.csv").open("x", encoding="utf-8", newline="") as stream:
        for row in rows:
            _row(stream, row)


def _inputs(trial: Record) -> Row:
    spec = CONDITIONS[trial.case]
    _, z = _draws(SEED, trial.block, spec.noise)
    z = z[-len(trial.time) :]
    rms = float(np.sqrt(np.mean(z**2)))
    ref = trial.reference[-5000:]
    return dict(
        case=trial.case,
        block=trial.block,
        family=spec.family,
        value=spec.value,
        noise=spec.noise,
        nominal_db=spec.db,
        realized_db=spec.db - 20 * math.log10(rms) if rms else None,
        onset_nonzero_noise_samples=int(np.count_nonzero(z[-5000:-4800])),
        lag1=float(np.corrcoef(z[:-1], z[1:])[0, 1]) if rms else None,
        history_ms=spec.history / 10,
        phase_rad=trial.phase,
        constant60_mhz=float(1000 * np.sqrt(np.mean((ref - 60) ** 2))),
        input_sha256=trial.input_sha256,
        trace_sha256=trial.trace_sha256,
    )


def _example(trial: Record, methods: list[str]) -> Iterator[Row]:
    event = CONDITIONS[trial.case].history
    for k in range(event - 200, len(trial.time)):
        yield dict(
            case=trial.case,
            block=trial.block,
            time_ms=(k - event) / 10,
            voltage_pu=float(trial.voltage[k]),
            reference_hz=float(trial.reference[k]),
            **dict(zip(methods, map(float, trial.predictions[:, k]), strict=True)),
        )


def _tables(evidence: Path, output: Path) -> dict[str, Any]:
    contract = read_plan(evidence)
    runtime = read_runtime(evidence)
    profile = fingerprint(contract)
    identity = checkpoint_id(profile, runtime)
    write_json(output / "runtime.json", runtime)
    check_inventory(evidence)
    methods = [s["estimator"] for s in contract["settings"]]
    write_json(output / "plan.json", contract)
    hashes = {}
    seen = set()
    scores: dict[str, dict[str, Array]] = {}
    timing = []
    cells = []
    failures = 0
    with (
        (output / "scores.csv").open("x", encoding="utf-8", newline="") as trials,
        (output / "trace.csv").open("x", encoding="utf-8", newline="") as traces,
        (output / "inputs.csv").open("x", encoding="utf-8", newline="") as inputs,
    ):
        for case, spec in CONDITIONS.items():
            errors = np.zeros((BLOCKS, 16, 200))
            collected = []
            for trial in records(evidence, case, identity):
                if trial.input_sha256 in seen:
                    raise ValueError("Duplicate input identity across scheduled cells")
                seen.add(trial.input_sha256)
                hashes[f"{case}-{trial.block:02}"] = trial.trace_sha256
                _row(inputs, _inputs(trial))
                if trial.block == 0 and case in ("F34", "F35"):
                    for item in _example(trial, methods):
                        _row(traces, item)
                result = score(trial.predictions, trial.reference)
                for i, method in enumerate(methods):
                    _row(
                        trials,
                        dict(
                            case=case,
                            block=trial.block,
                            estimator=method,
                            failure=trial.failures[i],
                            input_sha256=trial.input_sha256,
                            **{k: float(v[i]) for k, v in result.items()},
                        ),
                    )
                failures += sum(map(bool, trial.failures))
                collected.append(result)
                start = spec.history + 1
                errors[trial.block] = (
                    trial.predictions[:, start : start + 200]
                    - trial.reference[start : start + 200]
                )
            if len(collected) != BLOCKS:
                raise ValueError("Incomplete paired block")
            scores[case] = {
                key: np.stack([item[key] for item in collected]) for key in collected[0]
            }
            cells.extend(summarize_case(case, methods, scores[case]))
            if case in PRIMARY:
                timing.extend(timing_rows(case, methods, errors))
    _save(output, "timing", timing)
    _save(output, "cells", cells)
    with threadpool_limits(limits=1):
        effects = summarize_effects(methods, scores)
    for name, table in effects.items():
        _save(output, name, table)
    summary = {
        "schema": "panel-report-v1",
        "profile_sha256": profile,
        "evidence_sha256": fingerprint([profile, runtime, hashes]),
        "primary_evaluations": len(PRIMARY) * BLOCKS * len(methods),
        "supplemental_evaluations": (len(CONDITIONS) - len(PRIMARY))
        * BLOCKS
        * len(methods),
        "unique_inputs": len(seen),
        "method_failures": failures,
        "complete_post_cells": sum(
            row["eligible"] == BLOCKS and row["case"] in PRIMARY for row in cells
        ),
        "timing_pairs": len(timing),
        "timing_complete": sum(row["status"] == "ok" for row in timing),
    }
    write_json(output / "summary.json", summary)
    return summary


def _files(folder: Path) -> dict[str, str]:
    files = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            raise ValueError("Report links are not allowed")
        if name != "manifest.json" and path.is_file():
            files[name] = file_sha(path)
    return files


def write_report_inventory(folder: Path) -> None:
    """Seal the same report inventory for normal and instrumented runs."""
    write_json(
        folder / "manifest.json",
        {"schema": "panel-report-inventory-v1", "files": _files(folder)},
    )


def report_panel(
    evidence: Path,
    output: Path,
    expected_sha256: str | None = None,
) -> Row:
    from openfreqbench.reports.panel import render_page
    from openfreqbench.reports.panel_figures import render_figures
    from openfreqbench.reports.panel_trace import render_trace

    with new_directory(output) as stage:
        summary = _tables(evidence, stage)
        if (
            expected_sha256 is not None
            and summary["evidence_sha256"] != expected_sha256
        ):
            raise ValueError("Unexpected evidence digest")
        render_figures(stage)
        render_trace(stage)
        render_page(stage)
        write_report_inventory(stage)
    return summary


def verify_report(
    evidence: Path,
    report: Path,
    expected_sha256: str | None = None,
) -> Row:
    """Reconstruct observations, recompute every table and check offline HTML."""
    from openfreqbench.reports.panel import render_page

    manifest = json.loads((report / "manifest.json").read_bytes())
    files = _files(report)
    if manifest != {"schema": "panel-report-inventory-v1", "files": files}:
        raise ValueError("Report inventory mismatch")
    with TemporaryDirectory(prefix="ofb-check-") as tmp:
        folder = Path(tmp)
        summary = _tables(evidence, folder)
        if (
            expected_sha256 is not None
            and summary["evidence_sha256"] != expected_sha256
        ):
            raise ValueError("Unexpected evidence digest")
        render_page(folder)
        recomputed = _files(folder)
        plots = {
            f"figures/{figure}.{ext}"
            for figure in ("atlas", "noise", "timing", "event")
            for ext in ("svg", "pdf")
        }
        if set(files) != set(recomputed) | plots or any(
            files[k] != v for k, v in recomputed.items()
        ):
            raise ValueError("Report differs from rescored trials")
        return summary
