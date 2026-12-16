"""End-to-end workflow with Python, native code, stored traces and offline reports."""

import csv
import json

from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.io.trace_store import file_hash

runner = CliRunner()


def command(*args):
    result = runner.invoke(app, ["study", *map(str, args)])
    assert result.exit_code == 0, (result.output, result.exception)
    return result.output


def read_rows(path):
    with (path / "windows.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_full_workflow_and_rescore_saved_predictions(tmp_path, monkeypatch):
    folder = tmp_path / "study"
    command("run", "--engine", "python", "--runs", 2, "--output", folder)
    assert "Verified 2" in command("verify", folder)
    one = folder / "report"
    rows = read_rows(one)
    assert len(rows) == 12 and all(row["backend"] == "python-sample" for row in rows)
    assert all((one / f"diagnostic.{ext}").is_file() for ext in ("png", "svg", "pdf"))
    control = json.loads((one / "analysis.json").read_text())
    assert control["bootstrap"]["100ms"]["eligible"] == 2
    assert len(list((folder / "evidence" / "traces").glob("*.npz"))) == 2
    checksum = file_hash(folder / "evidence" / "manifest.json")

    def refuse(*args, **kwargs):
        raise AssertionError("Cannot call estimator during re-evaluation")

    monkeypatch.setattr("openfreqbench.runners.study.run_registered_pairs", refuse)
    monkeypatch.setattr("openfreqbench.runners.study.run_native_ibr", refuse)
    two = tmp_path / "new"
    command("report", folder, "--window-ms", 50, "-o", two)
    changed = read_rows(two)
    assert len(changed) == 12 and {x["key"] for x in changed} == {
        "1cy",
        "50ms",
        "150-500ms",
    }
    assert all(x["expected"] == "500" for x in changed if x["key"] == "50ms")
    for left, right in zip(rows, changed, strict=True):
        assert left["prediction_id"] == right["prediction_id"]
        assert left["evaluation_id"] != right["evaluation_id"]
    assert checksum == file_hash(folder / "evidence" / "manifest.json")
    assert (
        runner.invoke(app, ["study", "report", str(folder), "-o", str(one)]).exit_code
        != 0
    )
    (one / "windows.csv").write_text("changed")
    assert runner.invoke(app, ["study", "verify", str(folder)]).exit_code != 0
    next((folder / "evidence" / "traces").glob("*.npz")).write_bytes(b"bad")
    assert (
        runner.invoke(
            app,
            ["study", "report", str(folder), "-o", str(tmp_path / "invalid")],
        ).exit_code
        != 0
    )
    assert not (tmp_path / "invalid").exists()


def test_native_study_preserves_order_and_missing_coverage(tmp_path, native):
    folder = tmp_path / "native"
    recipe = tmp_path / "custom.yaml"
    recipe.write_text(
        DEFAULT.read_text()
        .replace("duration_s: 1.6", "duration_s: 0.55")
        .replace(
            "- id: ZeroCrossing\n  - id: EKF_Freq",
            "- id: EKF_Freq\n  - id: ZeroCrossing",
        ),
    )
    command("run", recipe, "--library", native.path, "--workers", 2, "-o", folder)
    assert "Verified 3" in command("verify", folder)
    rows = read_rows(folder / "report")
    assert rows[0]["method"] == "EKF_Freq" and rows[0]["backend"] == "cpp-block-v1"
    assert all(
        row["status"] == "incomplete" and row["rmse_hz"] == ""
        for row in rows
        if row["key"] == "100ms"
    )
    assert len(rows) == 18
    assert (
        runner.invoke(app, ["study", "run", str(recipe), "-o", str(folder)]).exit_code
        != 0
    )


def test_table_exports_verify_saved_evidence(tmp_path):
    source = tmp_path / "source"
    command("run", "--engine", "python", "--runs", 1, "--profiles", "-o", source)
    single = tmp_path / "csv"
    command("tables", source, "-o", single)
    assert {item.name for item in single.iterdir()} == {"summary.csv", "methods.md"}
    for_table = tmp_path / "all"
    command("tables", source, "-o", for_table, "--xlsx", "--parquet")
    assert {item.name for item in for_table.iterdir()} == {
        "summary.csv",
        "methods.md",
        "summary.parquet",
        "frames.parquet",
        "report.xlsx",
    }
    assert "ram_bytes" in (for_table / "methods.md").read_text(encoding="utf-8")
    run_file = source / "run.json"
    saved = run_file.read_text(encoding="utf-8")
    run_file.write_text(
        json.dumps({**json.loads(saved), "suite_sha256": "wrong"}),
        encoding="utf-8",
    )
    mismatch = tmp_path / "mismatch"
    rejected = runner.invoke(app, ["study", "tables", str(source), "-o", str(mismatch)])
    assert rejected.exit_code == 1 and not mismatch.exists()
    run_file.write_text(saved, encoding="utf-8")
    next((source / "evidence" / "traces").glob("*.npz")).write_bytes(b"corrupt")
    invalid = tmp_path / "rejected"
    result = runner.invoke(app, ["study", "tables", str(source), "-o", str(invalid)])
    assert result.exit_code == 1 and "Study error" in result.output
    assert not invalid.exists()
