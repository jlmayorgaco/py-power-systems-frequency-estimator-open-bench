"""Integration test for a two-run CLI benchmark."""

from __future__ import annotations

import json

from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.core.seed_schedule import SeedSchedule


def test_cli_run_quick_smoke(tmp_path):
    output_dir = tmp_path / "artifacts"
    config = {
        "benchmark": {
            "name": "test",
            "output_dir": str(output_dir),
            "n_runs": 2,
            "seed_start": 17,
        },
        "scenarios": [
            {"id": "G1_E1_1_Pure_60Hz", "params": {"fs_hz": 10000, "T_s": 0.3}},
        ],
        "estimators": [{"id": "ZeroCrossing", "params": {}}],
        "metrics": {"fs_hz": 10000, "f_nom": 60},
    }
    cfg_path = tmp_path / "test.yaml"
    cfg_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    result = CliRunner().invoke(app, ["run", str(cfg_path)])
    assert result.exit_code == 0, result.output

    reports = list(output_dir.glob("G1_E1_1_Pure_60Hz/ZeroCrossing/*_report.json"))
    assert len(reports) == 1
    report = json.loads(reports[0].read_text(encoding="utf-8"))
    assert report["scenario_id"] == "G1_E1_1_Pure_60Hz"
    assert report["method_id"] == "ZeroCrossing"
    assert report["n_runs"] == 2
    assert report["seed_start"] == 17
    assert [row["seed"] for row in report["per_seed"]] == SeedSchedule(17, 2).seeds()
    assert "RMSE_HZ" in report["aggregated"]
    assert all("RMSE_HZ" in row for row in report["per_seed"])
