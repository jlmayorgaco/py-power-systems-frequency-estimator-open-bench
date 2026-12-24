"""Generate or check a separate, deterministic publication directory."""

from __future__ import annotations

from collections import Counter
import csv
import math
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.research import Row
from openfreqbench.io.trace_store import file_hash, new_directory, write_json
from openfreqbench.metrics.candidate_report import (
    choose,
    paired_ci,
    timings,
    window_scores,
)
from openfreqbench.metrics.panel import paired
from openfreqbench.reports.candidate_plot import render_trace
from openfreqbench.reports.candidate_report import render_page, render_table
from openfreqbench.runners.candidate_data import Case, verified_cases


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    scale = max(map(abs, values))
    return (
        (math.fsum(x / scale for x in values) / len(values)) * scale if scale else 0.0
    )


def _median(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return float(median(present)) if present else None


def _intervals(
    data: list[list[float | None]],
    panel: bool,
) -> list[tuple[float | None, float | None]]:
    if not panel:
        return [paired_ci(col) for col in data]
    # Preserve the original panel's paired draws. Scale columns to avoid overflow.
    array = np.asarray(data, dtype=float).T
    scale = np.maximum(np.max(np.abs(array), axis=0), 1.0)
    _, lo, hi, _ = paired(array / scale)
    return [
        (float(a * s), float(b * s)) if math.isfinite(a) else (None, None)
        for a, b, s in zip(lo, hi, scale, strict=True)
    ]


def _summaries(case: Case, rows: list[Row], panel: bool) -> list[Row]:
    result = []
    for window in case.windows:
        selected = [r for r in rows if r["window"] == window]
        n = len(case.methods)
        candidate = selected[::n]
        differences = [
            [
                a["rmse_mhz"] - b["rmse_mhz"] if a["rmse_mhz"] is not None else None
                for a, b in zip(candidate, selected[i::n], strict=True)
            ]
            for i in range(1, n)
        ]
        intervals = _intervals(differences, panel)
        for index, method in enumerate(case.methods):
            group = selected[index::n]
            values = [r["rmse_mhz"] for r in group if r["rmse_mhz"] is not None]
            delta = lo = hi = None
            if index and len(values) == case.blocks:
                delta = _mean([x for x in differences[index - 1] if x is not None])
                lo, hi = intervals[index - 1]
            result.append(
                dict(
                    scenario=case.name,
                    window=window,
                    method=method,
                    eligible=len(values),
                    planned=case.blocks,
                    omitted=case.blocks - len(values),
                    mean_rmse_mhz=_mean(values),
                    candidate_minus_control_mhz=delta,
                    lo95_mhz=lo,
                    hi95_mhz=hi,
                    valid=sum(r["valid"] for r in group),
                    common=sum(r["common"] for r in group),
                    expected=sum(r["expected"] for r in group),
                    acquisition_ms=_median([r["acquisition_ms"] for r in group]),
                    recovery_ms=_median([r["recovery_ms"] for r in group]),
                    recovered=sum(r["recovery_ms"] is not None for r in group),
                ),
            )
    return result


def _scores(case: Case) -> list[Row]:
    rows = []
    for block in range(case.blocks):
        trial = case.read(block)
        args = (trial.reference, trial.predictions)
        delay = timings(*args, case.event, trial.reasons)
        for name, (start, stop) in case.windows.items():
            metrics = window_scores(*args, start, stop, trial.reasons)
            rejected = block in case.duplicates or any(
                m["rmse_mhz"] is None for m in metrics
            )
            for method, score, clock in zip(case.methods, metrics, delay, strict=True):
                if rejected:
                    score["rmse_mhz"] = None
                    score["reason"] = (
                        "duplicate_input"
                        if block in case.duplicates
                        else score["reason"] or "unavailable_contrast"
                    )
                rows.append(
                    dict(
                        scenario=case.name,
                        block=block,
                        seed=trial.seed,
                        input_sha256=trial.signal_sha256,
                        window=name,
                        start_sample=start,
                        stop_sample=stop,
                        method=method,
                        **score,
                        **clock,
                    ),
                )
    # The same waveform repeated under a new seed is not new evidence.
    identities = Counter(
        r["input_sha256"]
        for r in rows
        if r["window"] == next(iter(case.windows)) and r["method"] == "Candidate"
    )
    for row in rows:
        if identities[row["input_sha256"]] > 1:
            row.update(rmse_mhz=None, reason="duplicate_input")
    return rows


def _select(stage: Path, case: Case, rows: list[Row]) -> list[Row]:
    window = (
        "post"
        if "post" in case.windows
        else "100ms" if case.event is not None else "steady"
    )
    candidates = [
        r for r in rows if r["window"] == window and r["method"] == "Candidate"
    ]
    selections = choose([r["rmse_mhz"] for r in candidates])
    result = []
    for role, block in selections.items():
        row = candidates[block] if block is not None else {}
        path = ""
        if block is not None:
            path = f"figures/{case.name}-{block:03}.svg"
            target = stage / path
            if not target.exists():
                trace = case.read(block)
                title = f"{case.label} · seed {trace.seed} · block {block}"
                svg = render_trace(
                    title,
                    trace.voltage,
                    trace.reference,
                    trace.predictions,
                    case.event,
                )
                target.write_text(svg, encoding="utf8", newline="\n")
        result.append(
            dict(
                scenario=case.name,
                label=case.label,
                role=role,
                block=block,
                seed=row.get("seed"),
                input_sha256=row.get("input_sha256"),
                window=window,
                rmse_mhz=row.get("rmse_mhz"),
                reason=row.get("reason") if row else "no_eligible_trial",
                figure=path,
            ),
        )
    return result


def _inventory(folder: Path) -> dict[str, str]:
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected a report directory")
    files = {}
    for path in sorted(folder.rglob("*")):
        key = path.relative_to(folder).as_posix()
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Unexpected link in export")
        if path.is_file():
            files[key] = file_hash(path)
        elif not path.is_dir() or key != "figures":
            raise ValueError("Unexpected directory in export")
    return files


def _write_csv(path: Path, rows: list[Row]) -> None:
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _build(
    stage: Path,
    source: Path,
    expected: str,
    campaign: Path | None,
    campaign_sha256: str | None,
) -> Row:
    meta, cases = verified_cases(source, expected, campaign, campaign_sha256)
    (stage / "figures").mkdir()
    summaries: list[Row] = []
    selection: list[Row] = []
    with (
        (stage / "windows.csv").open("w", newline="", encoding="utf8") as stream,
        threadpool_limits(limits=1, user_api="blas"),
    ):
        writer = None
        for case in cases:
            rows = _scores(case)
            if writer is None:
                writer = csv.DictWriter(
                    stream,
                    fieldnames=list(rows[0]),
                    lineterminator="\n",
                )
                writer.writeheader()
            writer.writerows(rows)
            summaries.extend(_summaries(case, rows, campaign is not None))
            selection.extend(_select(stage, case, rows))
    _write_csv(stage / "summary.csv", summaries)
    _write_csv(stage / "selection.csv", selection)
    counts = dict(
        scenarios=len(selection) // 3,
        planned_trials=len(selection) // 3 * meta["blocks"],
        omitted_candidate_windows=sum(
            r["omitted"] for r in summaries if r["method"] == "Candidate"
        ),
    )
    (stage / "table.tex").write_text(
        render_table(summaries),
        encoding="utf8",
        newline="\n",
    )
    (stage / "index.html").write_text(
        render_page(meta, summaries, selection, counts),
        encoding="utf8",
        newline="\n",
    )
    write_json(
        stage / "report.json",
        dict(
            schema="ofb-candidate-report-v1",
            **meta,
            **counts,
            files=_inventory(stage),
        ),
    )
    return {**counts, "report_sha256": file_hash(stage / "report.json")}


def candidate_report(
    source: Path,
    expected: str,
    output: Path,
    *,
    campaign: Path | None = None,
    campaign_sha256: str | None = None,
    check: bool = False,
) -> Row:
    """Check every exported byte by rebuilding from the independently pinned arrays."""
    if any(
        output.resolve().is_relative_to(p.resolve())
        for p in (source, campaign)
        if p is not None
    ):
        raise ValueError("Write the report outside all original evidence")
    if check:
        actual = _inventory(output)
        with TemporaryDirectory() as tmp:
            stage = Path(tmp)
            result = _build(stage, source, expected, campaign, campaign_sha256)
            if _inventory(stage) != actual:
                raise ValueError("Export differs from recomputed evidence")
    else:
        with new_directory(output) as stage:
            result = _build(stage, source, expected, campaign, campaign_sha256)
    return {**result, "checked": check}
