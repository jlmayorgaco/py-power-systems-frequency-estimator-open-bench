"""Real CLI timing is opt-in and counted by realization, outside estimator code."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from typer.testing import CliRunner

from openfreqbench.cli.app import app


def test_profile_schema_and_tte(tmp_path):
    folder = tmp_path / "run"
    result = CliRunner().invoke(
        app,
        [
            "study",
            "run",
            "--engine",
            "python",
            "--profiles",
            "--runs",
            "2",
            "-o",
            str(folder),
        ],
    )
    assert result.exit_code == 0, (result.output, result.exception)
    schema = json.loads(
        (Path(__file__).parents[2] / "docs/next/run_schema.json").read_text(
            encoding="utf8",
        ),
    )
    data = json.loads((folder / "run.json").read_text())
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(data)
    assert data["seeds"] == {"project": 42, "numpy": 42, "random": None}
    assert len(data["realization_seeds"]) == 2
    times = json.loads((folder / "tte_summary.json").read_text())
    assert set(times["methods"]) == {"ZeroCrossing", "EKF_Freq"}
    for values in times["methods"].values():
        assert values["count"] == 2 and values["wall_ms"]["p50"] > 0
        assert values["process_cpu_ms"]["status"] in {
            "measured",
            "below_clock_resolution",
        }
    assert "profiles" in CliRunner().invoke(app, ["study", "run", "--help"]).stdout
