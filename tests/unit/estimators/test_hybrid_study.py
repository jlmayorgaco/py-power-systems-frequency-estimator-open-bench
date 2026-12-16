"""Fast logic checks for the preregistered hybrid synthetic study."""

from typing import Any

import pytest
from scripts.study_hybrid import (
    CALIBRATION_SEEDS,
    EVALUATION,
    add_blend_result,
    frequency_mae,
    improvement_vs_best,
)


def test_study_seed_sets_match_preregistered_counts_and_are_disjoint() -> None:
    evaluation_seeds = [seed for seeds in EVALUATION.values() for seed in seeds]
    assert len(CALIBRATION_SEEDS) == 12
    assert [len(seeds) for seeds in EVALUATION.values()] == [8, 8, 8]
    assert set(CALIBRATION_SEEDS).isdisjoint(evaluation_seeds)
    assert len(set(evaluation_seeds)) == 24


def test_mae_reports_successes_and_failures_without_imputation() -> None:
    records: list[dict[str, Any]] = [
        {"methods": {"A": {"valid": True, "absolute_error_hz": 0.1}}},
        {"methods": {"A": {"valid": False, "absolute_error_hz": None}}},
        {"methods": {"A": {"valid": True, "absolute_error_hz": 0.3}}},
    ]
    summary = frequency_mae(records)["A"]
    assert summary == {
        "attempted": 3,
        "successes": 2,
        "failures": 1,
        "mae_hz": 0.2,
    }


def test_improvement_is_relative_to_best_individual_and_allows_negative_result() -> (
    None
):
    assert improvement_vs_best(
        {"A": 0.2, "B": 0.1, "blend": 0.09},
        0.09,
    ) == pytest.approx(0.1)
    assert improvement_vs_best({"A": 0.2, "B": 0.1}, 0.12) == pytest.approx(-0.2)
    assert improvement_vs_best({"A": None}, None) is None


def test_shared_design_snr_cancels_from_normalized_blend_weights() -> None:
    variances: dict[str, dict[str, float | int | None]] = {
        "FFTPeak": {"variance_at_reference_snr_hz2": 0.01},
        "SRF_PLL": {"variance_at_reference_snr_hz2": 0.04},
        "EKF_Freq": {"variance_at_reference_snr_hz2": 0.09},
    }
    common: dict[str, Any] = {
        "center_time_s": 0.74995,
        "methods": {name: {"valid": True, "frequency_hz": 60.1} for name in variances},
    }
    at_ten = {**common, "snr_db": 10.0}
    at_thirty = {**common, "snr_db": 30.0}
    add_blend_result(at_ten, variances)
    add_blend_result(at_thirty, variances)
    assert (
        at_ten["methods"]["blend"]["weights"]
        == at_thirty["methods"]["blend"]["weights"]
    )
