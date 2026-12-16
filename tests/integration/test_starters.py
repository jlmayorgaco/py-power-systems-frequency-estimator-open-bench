"""Generate standalone projects from installed package resources."""

import os
from pathlib import Path
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app


@pytest.mark.parametrize(
    ("kind", "name"),
    [("estimator", "NewPhasor"), ("scenario", "IslandEvent")],
)
def test_execute_generated_project(tmp_path, kind, name):
    runner = CliRunner()
    output = tmp_path / name
    args = ["scaffold", kind, name, "--project", "-o", str(output)]
    assert runner.invoke(app, [*args, "--dry-run"]).exit_code == 0
    assert not output.exists()
    result = runner.invoke(app, args)
    assert result.exit_code == 0, (result.output, result.exception)
    assert (output / "README.md").is_file()
    assert (output / "config.json").is_file()
    test = next(output.glob("test_*.py"))
    assert runner.invoke(app, args).exit_code == 1
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("PYTEST_ADDOPTS", None)
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", test.name],
        cwd=output,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stdout + out.stderr


def test_invalid_starter_and_standalone_config(tmp_path):
    runner = CliRunner()
    assert (
        runner.invoke(
            app,
            ["scaffold", "estimator", "../bad", "-o", str(tmp_path)],
        ).exit_code
        == 2
    )
    assert (
        runner.invoke(
            app,
            ["scaffold", "config", "TinyTest", "-o", str(tmp_path)],
        ).exit_code
        == 0
    )
    config = Path(tmp_path) / "tiny_test.yaml"
    assert runner.invoke(app, ["run", str(config), "--dry-run"]).exit_code == 0
