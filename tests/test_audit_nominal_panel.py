"""Numerical checks for the fixed-frequency control audit."""

import numpy as np
import pytest
from scripts.audit_nominal_panel import CONTROL, groups, summarize, trial_scores


def fixture():
    # A 300 ms prehistory followed by 500 ms of post-event samples.
    time = np.arange(8001) / 10000
    reference = np.full(8001, 60.0)
    reference[3001:3201] = 60.2
    estimates = np.tile(reference, (16, 1))
    estimates[0] += 0.01
    return time, reference, estimates, [""] * 16


def test_scores_use_event_exclusion_and_common_support():
    time, reference, estimates, failures = fixture()
    estimates[1, 3001:3011] = np.nan
    scores, coverage, marginal = trial_scores(time, reference, estimates, failures, 200)
    assert coverage == pytest.approx(0.95)
    assert marginal[1] == pytest.approx(0.95)
    assert scores[0] == pytest.approx(10)
    assert scores[1] == pytest.approx(0)
    assert scores[16] == pytest.approx(200)


def test_failure_withholds_all_scores_without_dropping_trial():
    time, reference, estimates, failures = fixture()
    failures[3] = "ArithmeticError"
    scores, coverage, _ = trial_scores(time, reference, estimates, failures, 5000)
    assert coverage == 0
    assert np.isnan(scores).all()
    values = {"F01": np.ones((60, 17)), "F02": np.ones((60, 17))}
    values["F02"][2] = np.nan
    result = summarize(values, ["F01", "F02"])
    assert np.isnan(result[2]).all()
    assert np.all(result[0] == 1)


def test_groups_and_control_are_frozen():
    strata = groups()
    assert CONTROL == "fixed_60_hz"
    assert len(strata["all_primary"]) == 40
    assert strata["nominal_constant"] == [
        f"F{i:02}" for i in (*range(10, 18), *range(20, 26), 32, 33)
    ]
    assert len(strata["ramps_F01_F09"]) == 9
    assert set(strata["nominal_constant"]).isdisjoint(strata["dynamic_trajectory"])
    assert set(strata["nominal_constant"] + strata["dynamic_trajectory"]) == set(
        strata["all_primary"],
    )
    assert strata["supplement_N03"] == ["N03"]


def test_post_window_rmse_is_not_mean_absolute_error():
    time, reference, estimates, failures = fixture()
    scores, coverage, _ = trial_scores(time, reference, estimates, failures, 5000)
    assert coverage == 1
    assert scores[16] == pytest.approx(200 * np.sqrt(200 / 5000))
    assert scores[0] == pytest.approx(10)
