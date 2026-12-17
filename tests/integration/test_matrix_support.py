"""Support audit through verified matrix evidence."""

import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from openfreqbench.application import matrix
from openfreqbench.cli.app import app
from openfreqbench.io.matrix import export_matrix

SCENARIO = "G1_E2_Gaussian_Noise"


def test_complete_and_unavailable_cli(tmp_path: Path) -> None:
    runner = CliRunner()
    for methods, supported in [
        (["FFTPeak", "ZeroCrossing"], True),
        (["FFTPeak", "PI_GRU"], False),
    ]:
        output = tmp_path / str(supported)
        plan = matrix.plan_matrix(methods, [SCENARIO], 41000, 2)
        export_matrix(
            output,
            plan,
            matrix.evaluate_matrix(plan, weights=tmp_path / "missing"),
        )
        result = runner.invoke(app, ["matrix", "support", str(output)])
        assert result.exit_code == 0, result.output
        scenario = json.loads(result.stdout)["scenarios"][0]
        assert scenario["planned_groups"] == 2
        assert (scenario["effect"] is not None) == supported
        assert scenario["strict_supported_groups"] == (2 if supported else 0)
        if not supported:
            assert scenario["unavailable_groups"] == 2
            assert scenario["scored_common_samples"] > 0
            assert scenario["strict_common_samples"] == 0
        (output / "rows.csv").write_text("broken", encoding="utf-8")
        assert runner.invoke(app, ["matrix", "support", str(output)]).exit_code == 1


def test_finite_marginals_without_shared_samples(tmp_path: Path, monkeypatch) -> None:
    def predict(name, times, voltage, fs, nominal, weights, **kwargs):
        y = np.full(len(times), np.nan)
        start = 0 if name == "FFTPeak" else len(times) // 2
        y[start : start + len(times) // 2] = nominal
        valid = int(np.isfinite(y).sum())
        return {
            "method": name,
            "latency_samples": 0,
            "valid": valid,
            "valid_fraction": valid / len(times),
            "first_valid_sample": start,
            "weights_sha256": None,
            "reason": None,
            "config_sha256": "a" * 64,
        }, y

    monkeypatch.setattr(matrix, "_predict", predict)
    plan = matrix.plan_matrix(["FFTPeak", "ZeroCrossing"], [SCENARIO], 41000, 1)
    rows = matrix.evaluate_matrix(plan)
    assert all(r["rmse_hz"] is not None for r in rows)
    output = tmp_path / "disjoint"
    export_matrix(output, plan, rows)
    result = CliRunner().invoke(app, ["matrix", "support", str(output)])
    assert result.exit_code == 0, result.output
    scenario = json.loads(result.stdout)["scenarios"][0]
    assert scenario["empty_scored_overlap_groups"] == 1
    assert scenario["effect"] is None
    assert all(v["samples"] > 0 for v in scenario["marginal"].values())


def test_impossible_subset_score_rejected(tmp_path: Path) -> None:
    plan = matrix.plan_matrix(["FFTPeak", "ZeroCrossing"], [SCENARIO], 123, 2)
    rows = matrix.evaluate_matrix(plan)
    row = next(r for r in rows if 0 < r["common_samples"] < r["scored_samples"])
    row["common_rmse_hz"] = 1000.0
    with pytest.raises(ValueError, match="Common squared error"):
        export_matrix(tmp_path / "bad", plan, rows)


def test_one_method_does_not_make_a_comparison(tmp_path: Path) -> None:
    plan = matrix.plan_matrix(["FFTPeak"], [SCENARIO], 41000, 1)
    export_matrix(tmp_path / "one", plan, matrix.evaluate_matrix(plan))
    result = CliRunner().invoke(app, ["matrix", "support", str(tmp_path / "one")])
    case = json.loads(result.stdout)["scenarios"][0]
    assert case["effect"] is None
    assert case["withheld_reasons"] == ["single_method"]


def test_duplicate_input_withholds_even_with_shared_samples(
    tmp_path: Path,
    monkeypatch,
) -> None:
    original = matrix.build_case

    def same_case(name, seed, playback):
        return original(name, 41000, playback)

    monkeypatch.setattr(matrix, "build_case", same_case)
    plan = matrix.plan_matrix(["FFTPeak", "ZeroCrossing"], [SCENARIO], 41000, 2)
    output = tmp_path / "repeat"
    export_matrix(output, plan, matrix.evaluate_matrix(plan))
    result = CliRunner().invoke(app, ["matrix", "support", str(output)])
    assert result.exit_code == 0, result.output
    case = json.loads(result.stdout)["scenarios"][0]
    assert case["effect"] is None
    assert case["withheld_reasons"] == ["repeated_inputs"]
    assert list(case["repeated_input_hashes"].values()) == [[41000, 41001]]
