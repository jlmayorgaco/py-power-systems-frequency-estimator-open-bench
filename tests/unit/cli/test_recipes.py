"""CLI planning and safe starter recipes."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

runner = CliRunner()


def test_sample_and_preview_no_writes_or_estimation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OFB_NATIVE_LIBRARY", raising=False)
    monkeypatch.setattr(IbrFaultV1, "build", lambda *_: pytest.fail("generated signal"))
    monkeypatch.setattr(
        BaseEstimator,
        "__init__",
        lambda *_: pytest.fail("created estimator"),
    )
    result = runner.invoke(app, ["study", "plan"])
    assert result.exit_code == 0, result.exception
    plan = json.loads(result.output)
    assert (plan["engine"], plan["rows"], plan["evaluations"]) == ("python", 18, 6)
    assert plan["runs"] == len(plan["seeds"]) == 3
    assert len(plan["plan_sha256"]) == 64
    assert list(tmp_path.iterdir()) == []
    assert runner.invoke(app, ["study", "init"]).exit_code == 0
    recipe = tmp_path / "paired_ibr.yaml"
    assert recipe.read_text() == DEFAULT.read_text()
    assert (
        recipe.read_text()
        == (Path(__file__).resolve().parents[3] / "examples" / recipe.name).read_text()
    )
    recipe.write_text("schema_version: 22")
    assert runner.invoke(app, ["study", "init"]).exit_code != 0
    assert recipe.read_text() == "schema_version: 22"


def test_bad_recipe_does_not_start(tmp_path):
    recipe = tmp_path / "bad.yaml"
    recipe.write_text(
        DEFAULT.read_text().replace("schema_version: 1", "schema_version: 2"),
    )
    for operation in ("plan", "run"):
        result = runner.invoke(
            app,
            ["study", operation, str(recipe), "-o", str(tmp_path / "out")],
        )
        assert result.exit_code != 0 and "schema_version" in result.output
    assert not (tmp_path / "out").exists()


def test_native_library_must_be_explicit_or_configured(tmp_path, monkeypatch):
    monkeypatch.delenv("OFB_NATIVE_LIBRARY", raising=False)
    result = runner.invoke(app, ["study", "plan", "--engine", "native"])
    assert result.exit_code != 0 and "OFB_NATIVE_LIBRARY" in result.output
    result = runner.invoke(
        app,
        ["study", "plan", "--engine", "python", "--workers", "4"],
    )
    assert result.exit_code != 0 and "native" in result.output
