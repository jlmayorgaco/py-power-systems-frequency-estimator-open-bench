"""Resource budgets and failure reasons are independent of estimator accuracy."""

import logging
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import ValidationError
import pytest
from typer.testing import CliRunner

from openfreqbench.cli.app import app
from openfreqbench.metrics.fairness import UNITS, evaluate_fairness, log_compliance
from openfreqbench.scenarios.suite import (
    Budgets,
    ScenarioConfig,
    SuiteConfig,
    load_suite,
)

FOLDER = Path(__file__).parents[3] / "examples/suites"


@pytest.mark.parametrize("key", list(UNITS))
@pytest.mark.parametrize("invalid", [None, -1, float("inf"), float("nan"), True, "1"])
def test_strict_budget_validation(key, invalid):
    with pytest.raises(ValidationError, match=key):
        Budgets(**{key: invalid})


@pytest.mark.parametrize("key", list(UNITS))
def test_exact_threshold_epsilon_and_missing_data(key):
    df = pd.DataFrame({key: [1.0, 1.0 - 1e-10, 1.0 + 1e-10, None, np.inf, -0.1]})
    result = evaluate_fairness(df, Budgets(**{key: 1.0}))
    assert result.details.fair_pass.tolist() == [True, True, False, False, False, False]
    assert not result.as_dict()["pass"]
    assert result.details.fair_reasons[3] == f"{key}=NaN/Inf"
    assert list(result.details.columns) == [*UNITS, "fair_pass", "fair_reasons"]


def test_reason_order_and_logging(caplog):
    budget = Budgets(window_s=0.05, latency_ms_p95=20.0, rss_peak_mb=100)
    data = pd.DataFrame(
        {"window_s": [0.1], "latency_ms_p95": [25], "rss_peak_mb": [99]},
    )
    result = evaluate_fairness(data, budget)
    assert result.reasons == [
        "window_s: 0.1 > 0.05 (s); latency_ms_p95: 25.0 > 20 (ms)",
    ]
    with caplog.at_level(logging.INFO):
        log_compliance(result)
        log_compliance(evaluate_fairness(data, Budgets(window_s=0.1)))
    assert "#resource-budgets" in caplog.text and "passed" in caplog.text


def test_no_vacuous_pass_and_explicit_missing_policy():
    df = pd.DataFrame({"window_s": [0.05], "latency_ms_p95": [np.nan]})
    budget = Budgets(
        window_s=0.1,
        latency_ms_p95=10,
        ignore_missing=("latency_ms_p95",),
    )
    assert evaluate_fairness(df, budget).passed
    assert not evaluate_fairness(
        df,
        Budgets(latency_ms_p95=10, ignore_missing=("latency_ms_p95",)),
    ).passed
    with pytest.raises(ValueError):
        evaluate_fairness(df, Budgets())


def test_scenario_and_suite_hash_yaml_order_and_error_location(tmp_path):
    original = load_suite(FOLDER / "suite_pass.yaml")
    assert original.memory_budget == 100 and original.latency_budget == 10
    same = tmp_path / "same.yaml"
    raw = original.model_dump(mode="json", exclude_unset=True)
    import yaml

    same.write_text("# discarded comment\n" + yaml.safe_dump(raw, sort_keys=True))
    assert load_suite(same).sha256 == original.sha256
    assert (
        SuiteConfig.model_validate_json(
            original.model_dump_json(exclude_unset=True),
        ).sha256
        == original.sha256
    )
    params = raw["scenarios"][0]
    assert (
        ScenarioConfig(**params).sha256
        == ScenarioConfig(**dict(reversed(list(params.items())))).sha256
    )
    with pytest.raises(ValidationError):
        SuiteConfig(name="empty")
    same.write_text("name: broken\nscenarios: []\nbudgets: {}\n")
    with pytest.raises(ValueError, match=r"same\.yaml:2"):
        load_suite(same)
    same.write_text("name: one\nname: two\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_suite(same)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [("suite_pass.yaml", 0), ("suite_fail.yaml", 1)],
)
def test_cli_validates_and_checks_a_real_matrix(filename, expected):
    runner = CliRunner()
    base = ["fairness", "--suite", str(FOLDER / filename)]
    assert runner.invoke(app, [*base, "--check-only"]).exit_code == 0
    result = runner.invoke(
        app,
        [*base, "--summary", str(FOLDER / "observations.csv"), "--report-compliance"],
    )
    assert result.exit_code == expected, (result.output, result.exception)
    assert (
        "fair_pass" in result.output
        and ("FAIL" if expected else "PASS") in result.output
    )
    assert (
        runner.invoke(
            app,
            ["fairness", "--suite", str(FOLDER / "observations.csv"), "--check-only"],
        ).exit_code
        != 0
    )
