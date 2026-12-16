"""Exercise the separate registry matrix CLI through the main Typer application."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.application.matrix import PLAYBACK
from openfreqbench.cli.app import app
from openfreqbench.estimators.registry import EstimatorRegistry

NOISE = "G1_E2_Gaussian_Noise"
METHODS = ["--method", "ZeroCrossing", "--method", "Baseline_Passthrough"]


def test_plan_covers_the_registry_without_external_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["matrix", "plan"])
    assert result.exit_code == 0, result.output
    plan = json.loads(result.stdout)
    assert len(set(plan["methods"])) == 40
    assert len(set(plan["scenarios"])) == 28
    assert plan["cells"] == 1120 and plan["trials"] == 1
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "options",
    [
        ["--method", "unknown"],
        ["--scenario", "unknown"],
        [*METHODS, "--method", "ZeroCrossing"],
        ["--scenario", NOISE, "--scenario", NOISE],
        ["--seed", "-1"],
        ["--seed", str(2**32 - 1), "--trials", "2"],
        ["--trials", "0"],
        ["--workers", "33"],
    ],
)
def test_bad_request_creates_no_output(tmp_path: Path, options: list[str]) -> None:
    output = tmp_path / "run"
    result = CliRunner().invoke(app, ["matrix", "run", *options, "-o", str(output)])
    assert result.exit_code == 2, result.output
    assert not output.exists()


def test_two_workers_reproduce_serial_files_and_detect_tampering(
    tmp_path: Path,
) -> None:
    runner = CliRunner()
    options = [*METHODS, "--scenario", NOISE, "--seed", "40124", "--trials", "2"]
    plan = json.loads(runner.invoke(app, ["matrix", "plan", *options]).stdout)
    assert plan["cells"] == 4
    serial, parallel = tmp_path / "serial", tmp_path / "parallel"
    for workers, output in ((1, serial), (2, parallel)):
        args = ["matrix", "run", *options, "--workers", str(workers), "-o", str(output)]
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
        checked = runner.invoke(app, ["matrix", "verify", str(output)])
        assert checked.exit_code == 0 and checked.stdout == result.stdout
        assert 'Verified 4 cells | {"scored": 4}' in checked.stdout
        assert runner.invoke(app, args).exit_code == 1
        assert json.loads((output / "plan.json").read_bytes()) == plan
    assert {p.name: p.read_bytes() for p in serial.iterdir()} == {
        p.name: p.read_bytes() for p in parallel.iterdir()
    }
    rows = json.loads((serial / "rows.json").read_bytes())
    for i in (0, 2):
        base, zero = rows[i : i + 2]
        assert base["seed"] == zero["seed"] == 40124 + i // 2
        assert base["input_sha256"] == zero["input_sha256"]
        assert base["common_mask_sha256"] == zero["valid_mask_sha256"]
        assert base["common_samples"] == zero["valid"] < base["valid"]
        assert base["common_first_sample"] == zero["first_valid_sample"] > 0
    assert rows[0]["input_sha256"] != rows[2]["input_sha256"]
    with (serial / "rows.csv").open(encoding="utf-8", newline="") as stream:
        assert [float(r["rmse_hz"]) for r in csv.DictReader(stream)] == [
            r["rmse_hz"] for r in rows
        ]
    (serial / "rows.csv").write_bytes(b"tampered")
    failed = runner.invoke(app, ["matrix", "verify", str(serial)])
    assert failed.exit_code == 1 and "checksum" in failed.output


def test_replay_errors_invalid_and_unavailable_never_score(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    playback = tmp_path / "private-recording.csv"
    weights = tmp_path / "private-weights.pt"
    playback.write_text("t_s,v\n0,0\n0.001,0\n0.002,0\n", encoding="ascii")
    output = tmp_path / "run"

    def fail(*args: object) -> None:
        raise ArithmeticError("private model detail")

    monkeypatch.setattr(EstimatorRegistry.get("Goertzel"), "update", fail)
    args = [
        "matrix",
        "run",
        *METHODS,
        "--method",
        "PI_GRU",
        "--method",
        "Goertzel",
        "--scenario",
        PLAYBACK,
        "--playback",
        str(playback),
        "--weights",
        str(weights),
        "-o",
        str(output),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    rows = json.loads((output / "rows.json").read_bytes())
    assert {r["method"]: (r["status"], r["reason"]) for r in rows} == {
        "Baseline_Passthrough": ("observed", None),
        "ZeroCrossing": ("invalid", "no valid estimates"),
        "Goertzel": ("method_error", "ArithmeticError"),
        "PI_GRU": ("unavailable", "missing PI-GRU weights"),
    }
    assert all(r["rmse_hz"] is None and r["common_rmse_hz"] is None for r in rows)
    assert all(b"private" not in p.read_bytes() for p in output.iterdir())
    playback.unlink()
    assert CliRunner().invoke(app, ["matrix", "verify", str(output)]).exit_code == 0
