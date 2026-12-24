"""Focused tests for the local environment diagnostic."""

from __future__ import annotations

from importlib import metadata
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.application import lab_environment
from openfreqbench.cli.app import app
from openfreqbench.cli.commands.doctor import diagnostic


def test_version_lock_is_canonical_sorted_and_explicit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def version(name: str) -> str:
        if name == "missing-runtime":
            raise metadata.PackageNotFoundError(name)
        return "1.2.3"

    monkeypatch.setattr(lab_environment.metadata, "version", version)
    result = lab_environment.version_lock(("Foo_Bar", "numpy"))
    assert list(result) == sorted(result)
    assert result["foo-bar"] == "1.2.3"
    from openfreqbench._version import __version__

    assert result["openfreqbench"] == __version__
    with pytest.raises(ValueError, match="missing-runtime"):
        lab_environment.version_lock(("missing-runtime",))
    with pytest.raises(ValueError, match="distribution names"):
        lab_environment.version_lock(("https://example.test/pkg.whl",))


def test_doctor_json_and_dataset_are_private_metadata_only(tmp_path: Path) -> None:
    (tmp_path / "plan.json").write_text("{}", encoding="utf-8")
    (tmp_path / "runtime.json").write_text("{}", encoding="utf-8")
    traces = tmp_path / "traces"
    traces.mkdir()
    (traces / "F01-00.npz").write_bytes(b"fixture")
    result = diagnostic(tmp_path)
    assert result["dataset"] == {
        "kind": "paired-panel",
        "plan_metadata_present": True,
        "runtime_metadata_present": True,
        "inventory": {"expected_files": 5400, "observed_files": 1},
        "status": "metadata_only",
        "verified": False,
    }
    runner = CliRunner()
    output = runner.invoke(app, ["doctor", "--json", "--dataset", str(tmp_path)])
    assert output.exit_code == 0
    report = json.loads(output.stdout)
    assert "dataset" in report and report["dataset"]["verified"] is False
    assert str(tmp_path) not in output.stdout
    assert "source" not in output.stdout.lower()


def test_doctor_keeps_plain_text_smoke() -> None:
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "Environment:" in result.stdout
