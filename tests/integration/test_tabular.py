"""Parquet exports preserve verified frame data and source provenance."""

import csv
from dataclasses import replace
from datetime import datetime
import hashlib
import json

import numpy as np
from openpyxl import load_workbook
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore
from openfreqbench.reports.tabular import (
    export_tables,
    methods_appendix_markdown,
    write_methods_appendix,
)
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


@pytest.fixture
def store(tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    plan = load_recipe(root / "examples/paired_ibr.yaml", runs=1)
    params = {**dict(plan.parameters), "duration_s": 0.55}
    plan = replace(plan, parameters=tuple(sorted(params.items())))
    trial = next(
        run_registered_pairs(
            IbrFaultV1(**params),
            [method.id for method in plan.methods],
            master_seed=plan.master_seed,
            n_runs=1,
        ),
    )
    trace_store = DirectoryTraceStore(tmp_path / "study")
    trace_store.save(plan, [trial], {"code_sha256": "test-code", "revision": "fixture"})
    return trace_store, plan, trial


def test_frames_parquet_roundtrip_fixed_schema_units_and_provenance(
    store,
    tmp_path,
) -> None:
    trace_store, plan, trial = store
    result = export_tables(trace_store, tmp_path / "export", parquet=True)
    table = pq.read_table(result.frames_parquet)
    assert table.column_names == [
        "t",
        "f_est",
        "f_true",
        "rocof_est",
        "rocof_true",
        "estimator_id",
        "scenario_id",
        "seed",
        "sample_index",
        "valid",
        "signal_sha256",
    ]
    assert table.num_rows == trial.case.t_s.size * len(trial.predictions)
    metadata = table.schema.metadata
    assert metadata[b"schema_version"] == b"ofb-frames-v1"
    assert metadata[b"plan_sha256"]
    assert metadata[b"experiment_id"].decode() == plan.experiment_id
    assert json.loads(metadata[b"units"]) == {
        "f_est": "Hz",
        "f_true": "Hz",
        "rocof_est": "Hz/s",
        "rocof_true": "Hz/s",
        "t": "s",
    }
    first = table.to_pylist()[: trial.case.t_s.size]
    prediction = trial.predictions[0]
    np.testing.assert_allclose(
        [row["t"] for row in first],
        trial.case.t_s,
        rtol=0,
        atol=1e-12,
    )
    np.testing.assert_allclose(
        [row["f_est"] for row in first],
        prediction.frequency_hz,
        rtol=0,
        atol=1e-12,
        equal_nan=True,
    )
    np.testing.assert_allclose(
        [row["f_true"] for row in first],
        trial.case.reference_hz,
        rtol=0,
        atol=1e-12,
    )
    assert [row["sample_index"] for row in first] == list(range(trial.case.t_s.size))
    assert {row["estimator_id"] for row in first} == {prediction.method_id}
    assert all(row["rocof_est"] is None and row["rocof_true"] is None for row in first)
    assert metadata[b"rocof_note"].decode().startswith("RoCoF is null")

    summary = pq.read_table(result.summary_parquet)
    assert summary.schema.field("rmse_hz").type == pa.float64()
    assert summary.schema.field("expected").type == pa.int64()
    assert summary.schema.metadata[b"schema_version"] == b"ofb-summary-v1"
    assert (
        summary.schema.metadata[b"suite_sha"].decode()
        == metadata[b"plan_sha256"].decode()
    )
    assert summary.schema.metadata[b"export_time"].endswith(b"Z")
    summary_rows = summary.to_pylist()
    assert len(summary_rows) == len(trial.predictions) * len(
        trial.predictions[0].scores,
    )
    incomplete = next(row for row in summary_rows if row["rmse_hz"] is None)
    assert incomplete["coverage_fraction"] == pytest.approx(
        incomplete["valid"] / incomplete["expected"],
    )
    assert incomplete["fe_hz"] is None and incomplete["rfe_hz_per_s"] is None
    assert incomplete["tve"] is None and incomplete["latency_s"] is None
    assert incomplete["fairness_pass"] is None


def test_export_rejects_existing_output_and_disabled_formats(store, tmp_path) -> None:
    trace_store, _, _ = store
    default = export_tables(trace_store, tmp_path / "default-csv")
    assert default.summary_csv is not None and default.summary_csv.is_file()
    output = tmp_path / "export"
    export_tables(trace_store, output, parquet=True)
    with pytest.raises(FileExistsError):
        export_tables(trace_store, output, parquet=True)


def test_csv_subset_matches_parquet_scores_and_supports_rounding(
    store,
    tmp_path,
) -> None:
    trace_store, _, _ = store
    csv_path = export_tables(trace_store, tmp_path / "csv").summary_csv
    repeat_csv_path = export_tables(trace_store, tmp_path / "csv-repeat").summary_csv
    parquet_path = export_tables(
        trace_store,
        tmp_path / "parquet",
        parquet=True,
    ).summary_parquet
    rounded_path = export_tables(
        trace_store,
        tmp_path / "rounded",
        round_digits=3,
    ).summary_csv
    assert (
        csv_path is not None and parquet_path is not None and rounded_path is not None
    )
    assert repeat_csv_path is not None
    with csv_path.open(encoding="utf-8", newline="") as stream:
        csv_rows = list(csv.DictReader(stream, delimiter=","))
    repeat_rows = list(
        csv.DictReader(repeat_csv_path.open(encoding="utf-8", newline="")),
    )

    def normalize(rows):
        return [
            {key: value for key, value in row.items() if key != "export_time_utc"}
            for row in rows
        ]

    assert normalize(csv_rows) == normalize(repeat_rows)
    with csv_path.open(encoding="utf-8", newline="") as stream:
        header = stream.readline().strip()
    assert header.count(",") == len(csv_rows[0]) - 1
    timestamp = csv_rows[0]["export_time_utc"]
    datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    parquet_rows = pq.read_table(parquet_path).to_pylist()
    assert len(csv_rows) == len(parquet_rows)
    for csv_row, parquet_row in zip(
        csv_rows,
        sorted(
            parquet_rows,
            key=lambda row: (row["seed"], row["estimator_id"], row["window"]),
        ),
        strict=True,
    ):
        assert (int(csv_row["seed"]), csv_row["estimator_id"], csv_row["window"]) == (
            parquet_row["seed"],
            parquet_row["estimator_id"],
            parquet_row["window"],
        )
        if parquet_row["rmse_hz"] is None:
            assert csv_row["rmse_hz"] == ""
        else:
            assert float(csv_row["rmse_hz"]) == pytest.approx(
                parquet_row["rmse_hz"],
                abs=1e-15,
            )
    rounded_rows = list(csv.DictReader(rounded_path.open(encoding="utf-8", newline="")))
    for row in rounded_rows:
        if row["rmse_hz"]:
            assert float(row["rmse_hz"]) == round(float(row["rmse_hz"]), 3)
    with pytest.raises(ValueError, match="round_digits"):
        export_tables(trace_store, tmp_path / "invalid-round", round_digits=16)


def test_xlsx_has_two_styled_sheets_and_reproducible_binary(store, tmp_path) -> None:
    trace_store, _, _ = store
    first = export_tables(trace_store, tmp_path / "xlsx-a", xlsx=True).workbook_xlsx
    second = export_tables(trace_store, tmp_path / "xlsx-b", xlsx=True).workbook_xlsx
    assert first is not None and second is not None
    workbook = load_workbook(first, data_only=False)
    assert workbook.sheetnames == ["summary", "methods"]
    summary = workbook["summary"]
    methods = workbook["methods"]
    assert summary.freeze_panes == "A2"
    assert methods.freeze_panes == "A2"
    headers = {cell.value: cell.column for cell in summary[1]}
    assert summary.cell(2, headers["coverage_fraction"]).number_format == "0.00%"
    assert summary.cell(2, headers["tve"]).number_format == "0.00%"
    assert summary.cell(2, headers["rmse_hz"]).alignment.horizontal == "right"
    assert summary[1][0].font.bold
    assert summary[1][0].fill.fgColor.rgb.endswith("17324D")
    assert summary[2][0].fill.fgColor.rgb != summary[3][0].fill.fgColor.rgb
    from zipfile import ZipFile

    with ZipFile(first) as archive:
        assert {entry.date_time for entry in archive.infolist()} == {
            (2000, 1, 1, 0, 0, 0),
        }
        assert archive.read("docProps/core.xml").count(b"2000-01-01T00:00:00Z") == 2
    hash_a = hashlib.sha256(first.read_bytes()).hexdigest()
    hash_b = hashlib.sha256(second.read_bytes()).hexdigest()
    assert hash_a == hash_b


def test_methods_appendix_is_deterministic_and_covers_source_metadata(
    store,
    tmp_path,
) -> None:
    trace_store, plan, _ = store
    metadata = trace_store.metadata()
    first = methods_appendix_markdown(metadata)
    assert first == methods_appendix_markdown(metadata)
    assert first.count("\n### ") == len(plan.methods)
    assert "## Evaluation windows" in first
    assert "## Estimators" in first
    assert "## Machine card" in first
    assert "Sampling frequency: 10000.0 Hz" in first
    assert "not recorded in the store" in first
    assert "verified `DirectoryTraceStore`" in first
    path = write_methods_appendix(trace_store, tmp_path / "methods.md")
    assert path.read_text(encoding="utf-8") == first
    report = export_tables(trace_store, tmp_path / "with-methods", parquet=True)
    assert report.methods_markdown is not None
    assert report.methods_markdown.read_text(encoding="utf-8") == first
