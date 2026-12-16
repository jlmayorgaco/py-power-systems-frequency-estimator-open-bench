"""Integration tests for the legacy suite CLI."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.core.checkpoint import CheckpointManager
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.registry import EstimatorRegistry

runner = CliRunner()


def _config(tmp_path):
    return {
        "benchmark": {
            "name": "legacy",
            "output_dir": str(tmp_path / "artifacts"),
            "n_runs": 1,
        },
        "scenarios": [
            {"id": "G1_E1_1_Pure_60Hz", "params": {"fs_hz": 10000, "T_s": 0.2}},
            {"id": "G1_E1_Pure_50Hz", "params": {"fs_hz": 10000, "T_s": 0.2}},
        ],
        "estimators": [{"id": "ZeroCrossing"}],
        "metrics": {"fs_hz": 10000, "f_nom": 60},
    }


def _write_config(tmp_path):
    path = tmp_path / "suite.yaml"
    path.write_text(yaml.safe_dump(_config(tmp_path)), encoding="utf-8")
    return path


def test_legacy_suite_and_analysis_keep_scenario_identity(tmp_path):
    config = _write_config(tmp_path)
    result = runner.invoke(app, ["run", str(config), "--restart"])
    assert result.exit_code == 0, (result.output, result.exception)
    reports = list((tmp_path / "artifacts").rglob("*_report.json"))
    assert len(reports) == 2
    for path in reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        assert report["scenario_id"] == path.parent.parent.name
        assert isinstance(report["aggregated"]["RMSE_HZ"]["mean"], int | float)
    output = tmp_path / "analysis.md"
    analysis = runner.invoke(
        app,
        ["analyze", str(tmp_path / "artifacts"), "-o", str(output)],
    )
    assert analysis.exit_code == 0, (analysis.output, analysis.exception)
    text = output.read_text(encoding="utf-8")
    assert "| 1 | G1_E1_1_Pure_60Hz | ZeroCrossing |" in text
    assert "| 1 | G1_E1_Pure_50Hz | ZeroCrossing |" in text
    assert "n/a" not in text


def test_list_never_constructs_estimators(monkeypatch):
    def fail_init(*args, **kwargs):
        raise AssertionError("list must not instantiate estimators")

    monkeypatch.setattr(BaseEstimator, "__init__", fail_init)
    result = runner.invoke(app, ["list", "estimators"])
    assert result.exit_code == 0, result.output
    assert "Not Implemented" not in result.output
    for method in ("Prony", "MUSIC", "ESPRIT", "Hilbert_IF", "GRU_Regressor"):
        assert method in result.output
        assert f"{method} (Not Implemented)" not in result.output
        assert not EstimatorRegistry.is_scaffold(method)


def test_classical_estimators_execute_in_legacy_suite(tmp_path):
    config = _config(tmp_path)
    methods = {"Prony", "MUSIC", "ESPRIT", "Hilbert_IF"}
    config["estimators"] = [{"id": name} for name in sorted(methods)]
    path = tmp_path / "classical.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    result = runner.invoke(app, ["run", str(path), "--restart"])
    assert result.exit_code == 0, (result.output, result.exception)
    reports = list((tmp_path / "artifacts").rglob("*_report.json"))
    pairs = set()
    for report in reports:
        row = json.loads(report.read_text(encoding="utf-8"))
        pairs.add((row["method_id"], row["scenario_id"]))
        assert row["aggregated"]["RMSE_HZ"]["mean"] < 0.02
    assert pairs == {(name, s["id"]) for s in config["scenarios"] for name in methods}


def test_dry_run_does_not_write_or_prompt(tmp_path, monkeypatch):
    config = _write_config(tmp_path)

    def fail_dialog(*args, **kwargs):
        raise AssertionError("dry-run must not open checkpoint dialog")

    monkeypatch.setattr(CheckpointManager, "startup_dialog", fail_dialog)
    result = runner.invoke(app, ["run", str(config), "--dry-run", "--restart"])
    assert result.exit_code == 0, (result.output, result.exception)
    assert not (tmp_path / "artifacts").exists()
    out = tmp_path / "artifacts"
    out.mkdir()
    checkpoint = out / CheckpointManager.FILENAME
    checkpoint.write_text("sentinel", encoding="utf-8")
    result = runner.invoke(app, ["run", str(config), "--dry-run", "--restart"])
    assert result.exit_code == 0
    assert checkpoint.read_text(encoding="utf-8") == "sentinel"


def test_legacy_flat_reports_and_missing_metric(tmp_path):
    folder = tmp_path / "scenario" / "method"
    folder.mkdir(parents=True)
    (folder / "old_report.json").write_text(
        json.dumps({"RMSE_HZ": {"mean": 0.125, "std": 0.01, "n": 2}}),
        encoding="utf-8",
    )
    output = tmp_path / "legacy.md"
    result = runner.invoke(app, ["analyze", str(tmp_path), "-o", str(output)])
    assert result.exit_code == 0
    assert "| 1 | scenario | method | 0.125000 |" in output.read_text(encoding="utf-8")
    missing = runner.invoke(app, ["analyze", str(tmp_path), "-m", "UNKNOWN"])
    assert missing.exit_code == 0
    assert "No finite" in missing.output


@pytest.mark.parametrize("method", ["unknown_method", "GRU_Regressor"])
def test_unknown_or_scaffold_suite_is_rejected_without_writes(
    tmp_path,
    method,
    monkeypatch,
):
    monkeypatch.setattr(
        EstimatorRegistry,
        "_scaffold_classes",
        frozenset({EstimatorRegistry.get("GRU_Regressor")}),
    )
    config = _config(tmp_path)
    config["estimators"] = [{"id": method}]
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    result = runner.invoke(app, ["run", str(path), "--dry-run"])
    assert result.exit_code != 0
    assert not (tmp_path / "artifacts").exists()


def test_maximize_orders_coverage_and_leaves_missing_unranked(tmp_path):
    for method, value in [("low", 0.35), ("high", 0.95), ("absent", None)]:
        data = {
            "scenario_id": "test",
            "method_id": method,
            "aggregated": {"coverage": {"mean": value}},
        }
        (tmp_path / f"{method}_report.json").write_text(
            json.dumps(data),
            encoding="utf-8",
        )
    path = tmp_path / "result.md"
    result = runner.invoke(
        app,
        ["analyze", str(tmp_path), "-m", "coverage", "--maximize", "-o", str(path)],
    )
    assert result.exit_code == 0
    text = path.read_text(encoding="utf-8")
    assert "| 1 | test | high |" in text and "| n/a | test | absent |" in text
