"""Byte-level reproducibility checks for verified tabular exports."""

from dataclasses import replace
from datetime import datetime
import hashlib
from pathlib import Path

from openpyxl import load_workbook
import pyarrow.parquet as pq
import pytest

from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore
from openfreqbench.reports.tabular import export_tables
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


@pytest.fixture
def verified_store(tmp_path):
    root = Path(__file__).resolve().parents[2]
    plan = load_recipe(root / "examples/paired_ibr.yaml", runs=1)
    parameters = {**dict(plan.parameters), "duration_s": 0.55}
    plan = replace(plan, parameters=tuple(sorted(parameters.items())))
    trial = next(
        run_registered_pairs(
            IbrFaultV1(**parameters),
            [method.id for method in plan.methods],
            master_seed=plan.master_seed,
            n_runs=1,
        ),
    )
    store = DirectoryTraceStore(tmp_path / "study")
    store.save(plan, [trial], {"code_sha256": "stable-test-code"})
    return store


def test_summary_reader_closes_before_publication(
    verified_store,
    tmp_path,
    monkeypatch,
):
    """Even a retained reference must not keep the staged Parquet file open."""
    handles = []
    original_open = Path.open
    original_rename = Path.rename

    def record_open(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path.name == "summary.parquet" and stream.mode == "rb":
            handles.append(stream)
        return stream

    destination = tmp_path / "published"

    def check_handles(path, target):
        if target == destination:
            assert handles and all(stream.closed for stream in handles)
        return original_rename(path, target)

    monkeypatch.setattr(Path, "open", record_open)
    monkeypatch.setattr(Path, "rename", check_handles)
    export_tables(verified_store, destination, parquet=True)
    assert handles and (destination / "summary.parquet").is_file()


def _md5(path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_repeated_exports_have_stable_frames_and_normalized_summary_hashes(
    verified_store,
    tmp_path,
) -> None:
    first = export_tables(verified_store, tmp_path / "first", parquet=True)
    second = export_tables(verified_store, tmp_path / "second", parquet=True)
    assert first.frames_parquet is not None and second.frames_parquet is not None
    assert first.summary_parquet is not None and second.summary_parquet is not None
    assert _md5(first.frames_parquet) == _md5(second.frames_parquet)

    normalized_paths = []
    original_metadata = []
    for index, path in enumerate((first.summary_parquet, second.summary_parquet)):
        table = pq.read_table(path)
        metadata = dict(table.schema.metadata or {})
        original_metadata.append(metadata)
        assert b"export_time" in metadata
        normalized_metadata = {**metadata, b"export_time": b"2000-01-01T00:00:00Z"}
        assert normalized_metadata.keys() == metadata.keys()
        normalized = table.replace_schema_metadata(normalized_metadata)
        output = tmp_path / f"normalized-{index}.parquet"
        pq.write_table(normalized, output, compression="zstd", version="2.6")
        normalized_paths.append(output)
    assert original_metadata[0].keys() == original_metadata[1].keys()
    assert _md5(normalized_paths[0]) == _md5(normalized_paths[1])
    assert pq.read_table(normalized_paths[0]).equals(pq.read_table(normalized_paths[1]))


def test_repeated_xlsx_bytes_and_normalized_workbook_dates(
    verified_store,
    tmp_path,
) -> None:
    first = export_tables(
        verified_store,
        tmp_path / "xlsx-first",
        xlsx=True,
    ).workbook_xlsx
    second = export_tables(
        verified_store,
        tmp_path / "xlsx-second",
        xlsx=True,
    ).workbook_xlsx
    assert first is not None and second is not None
    assert _md5(first) == _md5(second)
    for path in (first, second):
        workbook = load_workbook(path, read_only=False, data_only=False)
        assert workbook.properties.created == datetime(2000, 1, 1)
        assert workbook.properties.modified == datetime(2000, 1, 1)
        assert workbook.sheetnames == ["summary", "methods"]
