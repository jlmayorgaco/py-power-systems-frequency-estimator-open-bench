"""Exercise the public exchange format with saved data and a user-defined method."""

import csv
import json
from pathlib import Path
import runpy

import numpy as np
import pytest
from typer.testing import CliRunner

from openfreqbench.adapters.python_function import python_function
from openfreqbench.cli.app import app
from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.io.trace_store import file_hash
from openfreqbench.runners.external import predict_study
from openfreqbench.stats.paired_bootstrap import bootstrap_rows

runner = CliRunner()


def run(*args, ok=True):
    result = runner.invoke(app, ["study", *map(str, args)])
    assert (result.exit_code == 0) == ok, (result.output, result.exception)
    return result.output


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    root = tmp_path_factory.mktemp("external")
    recipe = root / "input.yaml"
    recipe.write_text(DEFAULT.read_text().replace("fs_hz: 10000", "fs_hz: 1000"))
    run("run", recipe, "--engine", "python", "--runs", 3, "-o", root / "saved")
    return root / "saved"


def test_public_inputs_and_python_round_trip(study, tmp_path, monkeypatch):
    original = file_hash(study / "evidence/manifest.json")

    def fail(*args, **kwargs):
        raise AssertionError("Replayed a baseline")

    monkeypatch.setattr("openfreqbench.runners.study.run_registered_pairs", fail)
    monkeypatch.setattr("openfreqbench.runners.study.run_native_ibr", fail)
    public = tmp_path / "public"
    run("inputs", study, "-o", public)
    assert len(list(public.iterdir())) == 3
    predictions = tmp_path / "predictions"
    example = Path(__file__).resolve().parents[2] / "examples/my_estimator.py"
    estimate = runpy.run_path(str(example))["estimate"]
    pure_t = np.arange(1000) / 1000
    y = estimate(pure_t, np.sin(2 * np.pi * 60 * pure_t))
    np.testing.assert_allclose(y[10:-10], 60.0, atol=1e-8)
    assert np.isnan(y[:10]).all()
    predict_study(study, predictions, python_function("Hilbert", estimate))
    for path in public.iterdir():
        with path.open() as f:
            inputs = csv.DictReader(f)
            assert inputs.fieldnames == ["signal_sha256", "t_s", "v_pu"]
            first = next(inputs)
        with (predictions / path.name).open() as f:
            predicted = next(csv.DictReader(f))
        assert first["signal_sha256"] == predicted["signal_sha256"]
        assert first["t_s"] == predicted["t_s"]
        assert predicted["valid"] == "0" and predicted["frequency_hz"] == ""
    out = tmp_path / "result"
    run(
        "compare",
        study,
        "--predictions",
        predictions,
        "--method",
        "Hilbert",
        "-o",
        out,
    )
    info = json.loads((out / "comparison.json").read_text())
    assert info["mode"] == "offline" and info["manifest_sha256"] == original
    assert len(info["sources"]) == 3 and info["missing_seeds"] == []
    assert "Hilbert" in (out / "index.html").read_text(encoding="utf8")
    with (out / "windows.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 27
    for baseline in ("EKF_Freq", "ZeroCrossing"):
        summary = info["bootstrap"][baseline]["100ms"]
        assert summary["eligible"] == 3
        values = {
            (r["seed"], r["method"]): float(r["rmse_hz"])
            for r in rows
            if r["key"] == "100ms"
        }
        expected = np.mean(
            [
                values[p.stem, "Hilbert"] - values[p.stem, baseline]
                for p in public.iterdir()
            ],
        )
        assert summary["mean_hz"] == pytest.approx(expected)
    run("verify", study)


def test_missing_invalid_and_unmatched_cases(study, tmp_path):
    predictions = tmp_path / "out"
    predict_study(
        study,
        predictions,
        python_function("missing", lambda t, v: t * np.nan),
    )
    paths = sorted(predictions.iterdir())
    paths[0].unlink()
    args = ("compare", study, "--predictions", predictions, "--method")
    run(*args, "EKF_Freq", "-o", tmp_path / "collision", ok=False)
    out = tmp_path / "comparison"
    run(*args, "Missing", "-o", out)
    data = json.loads((out / "comparison.json").read_text())
    assert data["missing_seeds"] == [int(paths[0].stem)]
    item = data["bootstrap"]["ZeroCrossing"]["100ms"]
    assert (item["observed"], item["eligible"], item["planned"]) == (2, 0, 3)
    assert item["mean_hz"] is None
    paths[1].write_bytes(paths[2].read_bytes())
    assert "mismatch" in run(*args, "Wrong", "-o", tmp_path / "wrong", ok=False)
    assert not (tmp_path / "wrong").exists()
    with pytest.raises(ValueError, match="distinct"):
        bootstrap_rows([], [1], methods=("A", "A"))
