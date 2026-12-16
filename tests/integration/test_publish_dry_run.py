"""A public preview is an in-memory projection of a verified private bundle."""

import json
import socket

from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.cli.commands.publish import preview
from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.io.recipes import load_recipe
from openfreqbench.reports.reproduction_bundle import create_bundle
from openfreqbench.runners.study import run_study


def test_unknown_fields_and_sensitive_names_cannot_leak():
    data = preview(
        {
            "configuration": {
                "runs": 2,
                "scenario": {"id": "IBR_Fault_v1"},
                "path": r"C:\Users\Private",
                "key": "sensitive-canary",
            },
            "plan_sha256": "c" * 64,
            "sensitive-canary": "not public",
        },
    )
    payload = json.dumps(data)
    assert "sensitive-canary" not in payload and "Users" not in payload
    assert set(data["included"]["study.json"]) == {"scenario", "trials", "plan_sha256"}
    assert data["excluded"] and data["state"] == "private"


def test_local_cli_requires_verified_bundle_and_explicit_flag(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(socket.socket, "connect", fail)
    run_study(load_recipe(DEFAULT, runs=1, engine="python"), tmp_path / "study")
    folder = create_bundle(tmp_path / "study", tmp_path / "transport")
    runner = CliRunner()
    assert runner.invoke(app, ["publish", str(folder)]).exit_code != 0
    cmd = ["publish", str(folder), "--dry-run"]
    result = runner.invoke(app, cmd)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["included"]["study.json"]["trials"] == 1
    assert not (folder / "study.json").exists()
    (folder / "bundle.json").write_text("sensitive-canary")
    result = runner.invoke(app, cmd)
    assert result.exit_code != 0 and "sensitive-canary" not in result.output
