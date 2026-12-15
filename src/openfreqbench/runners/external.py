"""Exchange measurements and offline predictions with an existing paired study."""

from __future__ import annotations

import csv
from dataclasses import asdict, replace
from pathlib import Path
import re
from typing import Any

from openfreqbench.application.identity import digest
from openfreqbench.application.paired import BlockMethod
from openfreqbench.application.protocol import rescore
from openfreqbench.io.paired_export import score_rows
from openfreqbench.io.prediction_csv import read_prediction_csv
from openfreqbench.io.trace_store import (
    DirectoryTraceStore,
    file_hash,
    new_directory,
    protocol_from_plan,
    write_json,
)
from openfreqbench.reports.external import render_comparison
from openfreqbench.stats.paired_bootstrap import bootstrap_rows


def export_inputs(study: Path, output: Path) -> None:
    """Write only the public input for each realization, with no targets or scores."""
    store = DirectoryTraceStore(study / "evidence")
    with new_directory(output) as folder:
        for trial in store.read():
            case = trial.case
            with (folder / f"{case.seed}.csv").open(
                "x",
                newline="",
                encoding="utf-8",
            ) as stream:
                writer = csv.writer(stream)
                writer.writerow(("signal_sha256", "t_s", "v_pu"))
                writer.writerows(
                    (trial.signal_sha256, float(t), float(v))
                    for t, v in zip(case.t_s, case.v_pu, strict=True)
                )


def predict_study(study: Path, output: Path, method: BlockMethod) -> None:
    """Call a trusted local function on voltage records and save interchangeable CSVs."""
    store = DirectoryTraceStore(study / "evidence")
    with new_directory(output) as folder:
        for trial in store.read():
            case = trial.case
            values, mask = method.compute(case.v_pu.copy(), case.fs_hz, case.nominal_hz)
            with (folder / f"{case.seed}.csv").open(
                "x",
                newline="",
                encoding="utf-8",
            ) as stream:
                writer = csv.writer(stream)
                writer.writerow(("signal_sha256", "t_s", "frequency_hz", "valid"))
                writer.writerows(
                    (
                        trial.signal_sha256,
                        float(t),
                        float(y) if valid else "",
                        int(valid),
                    )
                    for t, y, valid in zip(case.t_s, values, mask, strict=True)
                )


def compare_csv(study: Path, predictions: Path, method: str, output: Path) -> Path:
    """Evaluate a third offline method against both stored baselines on the same grid."""
    store = DirectoryTraceStore(study / "evidence")
    info = store.metadata()
    plan = info["plan"]
    protocol = protocol_from_plan(plan)
    baselines = [item["id"] for item in plan["methods"]]
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", method)
        or method in baselines
    ):
        raise ValueError(
            "Provide a distinct method ID using letters, digits, dots, _ or -",
        )
    seeds = plan["seeds"]
    names = {f"{s}.csv" for s in seeds}
    found = {p.name for p in predictions.iterdir() if p.suffix.lower() == ".csv"}
    if not found or not found.issubset(names):
        raise ValueError("Expected prediction CSVs named after seeds in this study")
    rows: list[dict[str, Any]] = []
    sources = {}
    missing = []
    with new_directory(output) as folder:
        for trial in store.read():
            case = trial.case
            name = f"{case.seed}.csv"
            scored = rescore(trial, protocol)
            if name in found:
                path = predictions / name
                if not path.is_file() or path.is_symlink():
                    raise ValueError(
                        f"Expected a regular prediction file for seed {case.seed}",
                    )
                imported = read_prediction_csv(
                    path,
                    case,
                    method_id=method,
                    protocol=protocol,
                )
                sources[name] = imported.source_sha256
                scored = replace(
                    scored,
                    predictions=(*scored.predictions, imported.prediction),
                )
            else:
                missing.append(case.seed)
            rows.extend(score_rows(scored))

        results = {}
        for other in baselines:
            pair = (method, other)
            compared = bootstrap_rows(
                [row for row in rows if row["method"] in pair],
                seeds,
                methods=pair,
            )
            results[other] = {
                window.key: compared[window.key] for window in protocol.windows
            }
        metadata = {
            "schema": "ofb-external-comparison-v1",
            "method": method,
            "mode": "offline",
            "experiment_id": plan["experiment_id"],
            "plan_sha256": info["plan_sha256"],
            "manifest_sha256": file_hash(store.root / "manifest.json"),
            "protocol": asdict(protocol),
            "protocol_sha256": digest(asdict(protocol)),
            "sources": sources,
            "missing_seeds": missing,
            "difference": "candidate RMSE minus baseline RMSE in Hz",
            "bootstrap_seed": 42,
            "resamples": 2000,
            "bootstrap": results,
        }
        with (folder / "windows.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        render_comparison(folder / "index.html", metadata)
        metadata["files"] = {
            name: file_hash(folder / name) for name in ("windows.csv", "index.html")
        }
        write_json(folder / "comparison.json", metadata)
    return output / "index.html"
