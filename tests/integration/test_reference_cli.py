"""Exercise both local CSV adapters and the aggregate-only reference CLI."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "reference"
PHASE = EXAMPLE / "phase.csv"
FREQUENCY = EXAMPLE / "frequency.csv"
ARGS = [
    "reference",
    str(PHASE),
    str(FREQUENCY),
    "--nominal-hz",
    "50",
    "--report-rate-hz",
    "50",
    "--reference-rate-hz",
    "50",
    "--phase-source",
    "linear-phase",
    "--reference-source",
    "offset-control",
    "--time-base",
    "shared-trigger",
    "--kind",
    "simulated",
    "--uncertainty-mhz",
    "0",
]


def test_documented_example_is_repeatable_and_never_overwrites(tmp_path: Path) -> None:
    runner = CliRunner()
    raw = runner.invoke(app, ARGS)
    assert raw.exit_code == 0, raw.output
    assert raw.stdout == runner.invoke(app, ARGS).stdout
    assert PHASE.name not in raw.stdout and FREQUENCY.name not in raw.stdout
    result = json.loads(raw.stdout)
    assert result["schema"] == "ofb-reference-v1"
    assert result["phase_sha256"] == hashlib.sha256(PHASE.read_bytes()).hexdigest()
    assert (
        result["reference_sha256"] == hashlib.sha256(FREQUENCY.read_bytes()).hexdigest()
    )
    assert result["kind"] == "simulated" and result["uncertainty_mhz"] == 0.0
    assert result["pairs"] == result["interpolated_pairs"] == 1
    for name, age in (("increment", 10), ("slope5", 50)):
        assert result["methods"][name] == pytest.approx(
            {
                "count": 1,
                "measurement_age_ms": age,
                "bias_mhz": -10,
                "mae_mhz": 10,
                "rms_mhz": 10,
                "p95_abs_mhz": 10,
            },
            abs=1e-9,
            rel=0,
        )
    output = tmp_path / "result.json"
    args = [*ARGS, "-o", str(output)]
    assert runner.invoke(app, args).exit_code == 0
    assert runner.invoke(app, args).exit_code != 0
    assert json.loads(output.read_text(encoding="utf-8")) == result


def test_perturb_only_the_reference_file(tmp_path: Path) -> None:
    runner = CliRunner()
    control = json.loads(runner.invoke(app, ARGS).stdout)
    shifted = tmp_path / "negative-offset.csv"
    shifted.write_text(
        FREQUENCY.read_text(encoding="utf-8").replace("50.135", "50.115"),
        encoding="utf-8",
    )
    args = ARGS.copy()
    args[2] = str(shifted)
    result = json.loads(runner.invoke(app, args).stdout)
    assert result.pop("reference_sha256") != control.pop("reference_sha256")
    for method in result.pop("methods").values():
        assert method["bias_mhz"] == pytest.approx(10, abs=1e-9, rel=0)
    control.pop("methods")
    assert result == control


def test_measurement_scope_and_unknown_uncertainty() -> None:
    runner = CliRunner()
    field = json.loads(runner.invoke(app, [*ARGS[:-3], "field"]).stdout)
    assert field["kind"] == "field" and field["uncertainty_mhz"] is None
    assert "agreement only" in field["interpretation"]
    setpoint = json.loads(runner.invoke(app, [*ARGS[:-3], "setpoint"]).stdout)
    assert setpoint["kind"] == "setpoint" and setpoint["uncertainty_mhz"] is None
    assert "No calibration or traceability claim." in setpoint["interpretation"]
    lab = json.loads(
        runner.invoke(
            app,
            [*ARGS[:-3], "laboratory", "--uncertainty-mhz", "0.5"],
        ).stdout,
    )
    assert lab["kind"] == "laboratory" and lab["uncertainty_mhz"] == 0.5
    assert lab["methods"] == field["methods"] == setpoint["methods"]


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--kind", "laboratory"),
        ("--kind", "unknown"),
        ("--nominal-hz", "55"),
        ("--report-rate-hz", "0"),
        ("--reference-rate-hz", "60"),
        ("--uncertainty-mhz", "-1"),
        ("--uncertainty-mhz", "nan"),
        ("--uncertainty-mhz", "inf"),
        ("--time-base", " "),
        ("--reference-source", "Linear-Phase"),
        ("--phase-source", "/private/path"),
    ],
)
def test_reject_invalid_declarations(option: str, value: str) -> None:
    args = ARGS.copy()
    args[args.index(option) + 1] = value
    assert CliRunner().invoke(app, args).exit_code == 2


def test_reject_omitted_uncertainty_and_self_comparison(tmp_path: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(app, ARGS[:-2]).exit_code == 2
    assert runner.invoke(app, [*ARGS[:-3], "laboratory"]).exit_code == 2
    copy = tmp_path / "copy.csv"
    copy.write_bytes(PHASE.read_bytes())
    for path in (PHASE, copy):
        result = runner.invoke(app, [*ARGS[:2], str(path), *ARGS[3:]])
        assert result.exit_code == 2


@pytest.mark.parametrize(
    ("file_index", "old", "new"),
    [
        (1, "angle_deg", "angle_rad"),
        (1, "0,0\n", "0,0,50\n"),
        (1, "0,0\n", "0.0,0\n"),
        (1, "0,0\n", "0,nan\n"),
        (1, "0,0\n", "0,181\n"),
        (2, "frequency_hz", "frequency_mhz"),
        (2, "50.135", "0"),
        (2, "50.135", "inf"),
        (2, "50.135", '"missing quote'),
    ],
)
def test_invalid_csv_leaves_no_output(
    tmp_path: Path,
    file_index: int,
    old: str,
    new: str,
) -> None:
    path = tmp_path / "bad.csv"
    content = Path(ARGS[file_index]).read_text(encoding="utf-8")
    path.write_text(content.replace(old, new), encoding="utf-8")
    output = tmp_path / "result.json"
    args = [*ARGS, "-o", str(output)]
    args[file_index] = str(path)
    assert CliRunner().invoke(app, args).exit_code == 2
    assert not output.exists()
