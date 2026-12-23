"""CLI diagnostics distinguish local method checks and verified evidence."""

import json

import numpy as np
from typer.testing import CliRunner

from openfreqbench.application import research
from openfreqbench.cli.app import app


def test_check_method_contract_and_generated_example(tmp_path):
    runner = CliRunner()
    method = tmp_path / "method.py"
    created = runner.invoke(app, ["new-method", str(method)])
    assert created.exit_code == 0 and "check-method" in created.output
    checked = runner.invoke(app, ["check-method", str(method)])
    assert checked.exit_code == 0, checked.output
    assert json.loads(checked.output)["mode"] == "streaming"
    method.write_text("def estimate(t, v): return v[:-1]\n", encoding="utf-8")
    bad = runner.invoke(app, ["check-method", str(method)])
    assert bad.exit_code != 0 and "shape" in bad.output and "1999" in bad.output
    method.write_text(
        "def estimate(t, v): return v, [1] * len(v)\n",
        encoding="utf-8",
    )
    bad = runner.invoke(app, ["check-method", str(method)])
    assert bad.exit_code != 0 and "boolean validity" in bad.output


def test_verified_json_separates_integrity_execution_and_support(tmp_path, monkeypatch):
    def predict(name, times, voltage, fs, nominal, weights):
        values = np.full(times.shape, float(nominal))
        if name == "EKF_Freq":
            values[5000:] = np.nan
        return {"reason": None}, values

    monkeypatch.setattr(research, "_predict", predict)
    method = tmp_path / "method.py"
    method.write_text(
        "import numpy as np\ndef estimate(t, v): return np.full_like(t, 60)\n",
        encoding="utf-8",
    )
    folder = tmp_path / "results"
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["benchmark", str(method), "--trials", "1", "-o", str(folder)],
    )
    assert result.exit_code == 0, result.output
    method.write_text("raise RuntimeError('must not execute')\n", encoding="utf-8")
    result = runner.invoke(app, ["verify-benchmark", str(folder), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["integrity"]["status"] == "verified"
    assert data["candidate_execution"]["reexecuted"] is False
    assert data["candidate_execution"]["status"] == "recorded"
    assert data["statistical_support"]["status"] == "withheld"
    assert data["statistical_support"]["usable_comparisons"] == 0
    (folder / "scores.csv").write_text("changed", encoding="utf-8")
    result = runner.invoke(app, ["verify-benchmark", str(folder), "--json"])
    assert result.exit_code != 0
    data = json.loads(result.output)
    assert data["integrity"]["status"] == "failed"
    assert data["statistical_support"]["status"] == "unknown"
