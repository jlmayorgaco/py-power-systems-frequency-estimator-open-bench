"""Tests for vectorized FE/RFE and deadline aggregation."""

import numpy as np
import pandas as pd
import pytest

from openfreqbench.reports.tabular_metrics import deadline_score, percentile_metrics


def test_percentiles_match_manual_numpy_quantiles_with_fixed_columns() -> None:
    frame = pd.DataFrame(
        {
            "scenario_id": ["A", "A", "A", "A"],
            "estimator_id": ["EKF"] * 4,
            "fe_hz": [0.1, 0.4, 0.2, np.nan],
            "rfe_hz_per_s": [1.0, 3.0, 2.0, np.nan],
        },
    )
    result = percentile_metrics(frame)
    assert list(result.columns) == [
        "scenario_id",
        "estimator_id",
        "metric",
        "p50",
        "p95",
        "n_valid",
        "unit",
        "status",
    ]
    for metric, values, unit in (
        ("fe_hz", np.array([0.1, 0.4, 0.2]), "Hz"),
        ("rfe_hz_per_s", np.array([1.0, 3.0, 2.0]), "Hz/s"),
    ):
        row = result[result["metric"] == metric].iloc[0]
        np.testing.assert_allclose(
            [row["p50"], row["p95"]],
            np.percentile(values, [50, 95]),
        )
        assert row["n_valid"] == 3 and row["unit"] == unit and row["status"] == "ok"


def test_percentiles_keep_empty_metrics_explicit_and_do_not_infer_missing_columns() -> (
    None
):
    empty = percentile_metrics(
        pd.DataFrame({"fe_hz": [np.nan], "rfe_hz_per_s": [None]}),
    )
    assert empty["status"].tolist() == ["no_data", "no_data"]
    assert empty["n_valid"].tolist() == [0, 0]
    assert empty["p50"].isna().all() and empty["p95"].isna().all()
    with pytest.raises(ValueError, match="rfe_hz_per_s"):
        percentile_metrics(pd.DataFrame({"fe_hz": [0.1]}))


def test_deadline_score_inclusive_and_exclusive_and_missing_denominator() -> None:
    frame = pd.DataFrame(
        {
            "scenario_id": ["A", "A", "A", "B"],
            "estimator_id": ["EKF"] * 4,
            "latency_s": [1.0, 1.1, np.nan, 0.2],
            "deadline_s": [1.0, 1.0, 1.0, 0.2],
        },
    )
    inclusive = deadline_score(frame, inclusive=True)
    exclusive = deadline_score(frame, inclusive=False)
    row_in = inclusive[inclusive["scenario_id"] == "A"].iloc[0]
    row_ex = exclusive[exclusive["scenario_id"] == "A"].iloc[0]
    assert row_in["n_total"] == 3 and row_in["n_scored"] == 2
    assert row_in["n_on_time"] == 1 and row_in["deadline_score"] == 0.5
    assert row_ex["n_scored"] == 2 and row_ex["n_on_time"] == 0
    row_b = inclusive[inclusive["scenario_id"] == "B"].iloc[0]
    assert row_b["n_on_time"] == 1


def test_deadline_controls_reject_bad_semantics_and_units() -> None:
    with pytest.raises(ValueError, match="inclusive"):
        deadline_score(pd.DataFrame({"latency_s": [0.1], "deadline_s": [0.2]}), inclusive=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="nonnegative"):
        deadline_score(pd.DataFrame({"latency_s": [-0.1], "deadline_s": [0.2]}))
    with pytest.raises(ValueError, match="Missing required"):
        deadline_score(pd.DataFrame({"latency_s": [0.1]}))
