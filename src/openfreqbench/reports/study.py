"""Regenerate the report from verified predictions, with no estimator factory."""

from __future__ import annotations

import csv
from dataclasses import asdict
import json
from pathlib import Path

from openfreqbench.application.identity import digest, evaluation_id
from openfreqbench.application.ports import TraceStore
from openfreqbench.application.protocol import EvaluationProtocol, rescore
from openfreqbench.io.paired_export import score_rows
from openfreqbench.io.trace_store import (
    file_hash,
    new_directory,
    protocol_from_plan,
    trace_arrays,
    write_json,
)
from openfreqbench.reports.ibr import render_report
from openfreqbench.stats.paired_bootstrap import bootstrap_rows


def make_report(
    store: TraceStore,
    output: Path,
    *,
    window_ms: int | None = None,
) -> Path:
    """Recompute all window scores from saved traces. Publish a new directory only."""
    info = store.metadata()
    plan = info["plan"]
    params = plan["scenario"]["parameters"]
    rule = protocol_from_plan(plan)
    if window_ms is not None:
        rule = EvaluationProtocol.event(params["nominal_hz"], window_ms=window_ms)
    rows = []
    first = None
    for trial, record in zip(store.read(), info["cases"], strict=True):
        if first is None:
            first = trace_arrays(trial)
        updated = rescore(trial, rule)
        ids = {}
        for pred, stored in zip(
            updated.predictions,
            record["predictions"],
            strict=True,
        ):
            key = stored["prediction_id"]
            ids[pred.method_id] = {
                "prediction_id": key,
                "evaluation_id": evaluation_id(trial.case, pred, key, rule),
            }
        for row in score_rows(updated):
            rows.append({**row, **ids[row["method"]]})
    if first is None or "reference" not in first:
        raise ValueError("The IBR report requires a reference and at least one trial")
    intervals = bootstrap_rows(rows, plan["seeds"], seed=42, n_resamples=2000)
    intervals = {window.key: intervals[window.key] for window in rule.windows}
    metadata = {
        **info["provenance"],
        "experiment_id": plan["experiment_id"],
        "plan_sha256": info["plan_sha256"],
        "workers": plan["workers"],
        "protocol": asdict(rule),
        "protocol_sha256": digest(asdict(rule)),
        "bootstrap_seed": 42,
        "resamples": 2000,
        "bootstrap": intervals,
    }
    with new_directory(output) as folder:
        with (folder / "windows.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        render_report(
            folder,
            params=params,
            trace=first,
            rows=rows,
            seeds=plan["seeds"],
            provenance=metadata,
        )
        metadata["files"] = {
            path.name: file_hash(path) for path in sorted(folder.iterdir())
        }
        write_json(folder / "analysis.json", metadata)
        (folder / "analysis.sha256").write_text(
            file_hash(folder / "analysis.json"),
            encoding="ascii",
        )
    return output / "index.html"


def verify_report(folder: Path, plan_sha256: str) -> None:
    if (folder / "analysis.sha256").read_text(encoding="ascii").strip() != file_hash(
        folder / "analysis.json",
    ):
        raise ValueError("Analysis checksum mismatch")
    data = json.loads((folder / "analysis.json").read_text(encoding="utf-8"))
    if data["plan_sha256"] != plan_sha256:
        raise ValueError("Report belongs to a different plan")
    expected = {
        "windows.csv",
        "window_analysis.csv",
        "paired.json",
        "index.html",
        "diagnostic.png",
        "diagnostic.pdf",
        "diagnostic.svg",
    }
    if set(data["files"]) != expected:
        raise ValueError("Unexpected report contents")
    for name, expected_hash in data["files"].items():
        path = folder / name
        if path.is_symlink() or file_hash(path) != expected_hash:
            raise ValueError(f"Report checksum mismatch for {name}")
