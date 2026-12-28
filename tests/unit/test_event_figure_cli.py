"""CLI tests for the independent, local event-figure command."""

import csv
import hashlib
import json
from pathlib import Path

from typer.testing import CliRunner

from openfreqbench._version import __version__
from openfreqbench.cli.app import app


def test_event_figure_cli(tmp_path: Path) -> None:
    source = tmp_path / "private.csv"
    source.write_bytes(
        b"time_s,voltage_pu,reference_hz,estimate_hz\n"
        b"0,0,60,60\n0.010,0.8,,61\n0.021,-0.5,59,58.75\n",
    )
    out = tmp_path / "paper"
    runner = CliRunner()
    args = ["event-figure", str(source), "-o", str(out), "--event-s", "0.010"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    manifest = (out / "manifest.json").read_text(encoding="utf-8")
    assert "private.csv" not in manifest
    data = json.loads(manifest)
    assert data["openfreqbench_version"] == __version__
    assert data["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert data["event_s"] == 0.01
    assert data["zoom_ms"] == 30
    with (out / "source_values.csv").open(encoding="utf-8", newline="") as f:
        assert [row["error_mhz"] for row in csv.DictReader(f)] == ["0", "", "-250"]
    assert runner.invoke(app, args).exit_code == 1
    assert (out / "manifest.json").read_text(encoding="utf-8") == manifest
    args[3] = str(tmp_path / "invalid")
    assert runner.invoke(app, [*args, "--zoom-ms", "-1"]).exit_code != 0
    assert not (tmp_path / "invalid").exists()
