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
    assert bad.exit_code != 0 and "shape" in bad.output and "19999" in bad.output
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


def test_profile_length_reset_and_no_support(tmp_path):
    runner = CliRunner()
    method = tmp_path / "method.py"
    method.write_text(
        "def estimate(t, v):\n"
        "    if len(v) != 20000: raise ValueError('profile length required')\n"
        "    return v\n",
        encoding="utf-8",
    )
    checked = runner.invoke(app, ["check-method", str(method)])
    assert checked.exit_code == 0, checked.output
    assert json.loads(checked.output)["samples"] == 20000
    method.write_text("def estimate(t, v): return v * float('nan')\n", encoding="utf-8")
    checked = runner.invoke(app, ["check-method", str(method)])
    assert checked.exit_code == 0
    assert json.loads(checked.output)["status"] == "no_support"
    assert json.loads(checked.output)["valid"] == 0
    counter = tmp_path / "counter"
    method.write_text(
        "from pathlib import Path\n"
        f"p = Path({str(counter)!r})\n"
        "def estimate(t, v):\n"
        "    n = int(p.read_text()) if p.exists() else 0\n"
        "    p.write_text(str(n+1))\n"
        "    return v + n\n",
        encoding="utf-8",
    )
    checked = runner.invoke(app, ["check-method", str(method)])
    assert checked.exit_code != 0 and "Reset check failed" in checked.output


def test_version_requires_inventoried_plan(tmp_path):
    import hashlib

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    plan = json.dumps(
        {
            "mode": "offline",
            "method_sha256": "a" * 64,
            "seed": 1,
            "trials": 1,
            "package_version": "999.0",
        },
    ).encode()
    (tmp_path / "plan.json").write_bytes(plan)
    manifest = json.dumps(
        {
            "schema": "ofb-research-evidence-v1",
            "files": {"plan.json": "0" * 64},
        },
    ).encode()
    (tmp_path / "manifest.json").write_bytes(manifest)
    (tmp_path / "manifest.sha256").write_bytes((sha(manifest) + "\n").encode())
    runner = CliRunner()
    result = runner.invoke(app, ["verify-benchmark", str(tmp_path), "--json"])
    assert result.exit_code != 0
    assert "checksum mismatch" in json.loads(result.output)["integrity"]["reason"]
    manifest = json.dumps(
        {
            "schema": "ofb-research-evidence-v1",
            "files": {"plan.json": sha(plan)},
        },
    ).encode()
    (tmp_path / "manifest.json").write_bytes(manifest)
    (tmp_path / "manifest.sha256").write_bytes((sha(manifest) + "\n").encode())
    result = runner.invoke(app, ["verify-benchmark", str(tmp_path), "--json"])
    reason = json.loads(result.output)["integrity"]["reason"]
    assert result.exit_code != 0 and "999.0" in reason and "Installed version" in reason


def test_verified_json_records_failed_candidate(tmp_path, monkeypatch):
    def predict(name, times, voltage, fs, nominal, weights):
        return {"reason": None}, np.full(times.shape, float(nominal))

    monkeypatch.setattr(research, "_predict", predict)
    method = tmp_path / "method.py"
    method.write_text("def estimate(t, v): return v[:-1]\n", encoding="utf-8")
    folder = tmp_path / "results"
    runner = CliRunner()
    run = runner.invoke(
        app,
        ["benchmark", str(method), "--trials", "1", "-o", str(folder)],
    )
    assert run.exit_code != 0 and (folder / "scores.csv").is_file()
    result = runner.invoke(app, ["verify-benchmark", str(folder), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["integrity"]["status"] == "verified"
    assert data["candidate_execution"]["status"] == "failed"
    assert data["candidate_execution"]["failed_trials"] == 5
    assert data["statistical_support"]["status"] == "withheld"
