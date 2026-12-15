"""Unit tests for stats/ranking.py (OFB-024)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.stats.models import RankingResult
from openfreqbench.stats.ranking import (
    kendalls_w,
    mean_pairwise_spearman,
    rank_estimators,
    rank_stability,
)

# ── fixtures ──────────────────────────────────────────────────────────────────

# Perfect agreement: estimator A always best, C always worst
PERFECT_SCORES = {
    "A": {"S1": 0.001, "S2": 0.002, "S3": 0.001},
    "B": {"S1": 0.005, "S2": 0.006, "S3": 0.005},
    "C": {"S1": 0.010, "S2": 0.011, "S3": 0.010},
}

# Complete disagreement: rank order reverses across scenarios
REVERSED_SCORES = {
    "A": {"S1": 0.001, "S2": 0.010},
    "B": {"S1": 0.005, "S2": 0.005},
    "C": {"S1": 0.010, "S2": 0.001},
}


# ── rank_estimators ───────────────────────────────────────────────────────────


def test_rank_estimators_best_has_rank_one():
    ranks = rank_estimators(PERFECT_SCORES)
    assert ranks["A"] < ranks["B"] < ranks["C"]
    assert ranks["A"] == pytest.approx(1.0)


def test_rank_estimators_lower_is_better_default():
    ranks = rank_estimators(PERFECT_SCORES, lower_is_better=True)
    assert ranks["A"] < ranks["C"]


def test_rank_estimators_higher_is_better():
    """When higher is better, the estimator with the highest value gets rank 1."""
    scores = {
        "A": {"S1": 10.0, "S2": 10.0},
        "B": {"S1": 5.0, "S2": 5.0},
    }
    ranks = rank_estimators(scores, lower_is_better=False)
    assert ranks["A"] < ranks["B"]


def test_rank_estimators_empty_returns_empty():
    assert rank_estimators({}) == {}


# ── kendalls_w ────────────────────────────────────────────────────────────────


def test_kendalls_w_perfect_agreement_is_one():
    # Build rank matrix where all scenarios agree
    rank_mat = np.array([[1, 1, 1], [2, 2, 2], [3, 3, 3]], dtype=float)
    w = kendalls_w(rank_mat)
    assert w == pytest.approx(1.0, abs=1e-6)


def test_kendalls_w_range():
    rank_mat = np.array([[1, 3], [2, 2], [3, 1]], dtype=float)
    w = kendalls_w(rank_mat)
    assert 0.0 <= w <= 1.0


def test_kendalls_w_too_few_cols_returns_nan():
    rank_mat = np.array([[1], [2], [3]], dtype=float)
    assert math.isnan(kendalls_w(rank_mat))


def test_kendalls_w_too_few_rows_returns_nan():
    rank_mat = np.array([[1, 2, 3]], dtype=float)
    assert math.isnan(kendalls_w(rank_mat))


def test_kendalls_w_not_1d_returns_nan():
    assert math.isnan(kendalls_w(np.array([1, 2, 3])))


# ── mean_pairwise_spearman ────────────────────────────────────────────────────


def test_spearman_identical_rankings_is_one():
    rank_mat = np.array([[1, 1], [2, 2], [3, 3]], dtype=float)
    rho = mean_pairwise_spearman(rank_mat)
    assert rho == pytest.approx(1.0, abs=1e-6)


def test_spearman_reversed_rankings_is_minus_one():
    rank_mat = np.array([[1, 3], [2, 2], [3, 1]], dtype=float)
    rho = mean_pairwise_spearman(rank_mat)
    assert rho == pytest.approx(-1.0, abs=1e-6)


def test_spearman_single_scenario_returns_nan():
    rank_mat = np.array([[1], [2], [3]], dtype=float)
    assert math.isnan(mean_pairwise_spearman(rank_mat))


# ── rank_stability ────────────────────────────────────────────────────────────


def test_rank_stability_returns_result():
    r = rank_stability(PERFECT_SCORES)
    assert isinstance(r, RankingResult)


def test_rank_stability_perfect_agreement_high_w():
    r = rank_stability(PERFECT_SCORES)
    assert r.kendalls_w > 0.95


def test_rank_stability_reversed_low_w():
    r = rank_stability(REVERSED_SCORES)
    # Rank order reverses → low concordance
    assert r.kendalls_w < 0.5


def test_rank_stability_ordered_estimators():
    r = rank_stability(PERFECT_SCORES)
    assert r.estimators[0] == "A"
    assert r.estimators[-1] == "C"


def test_rank_stability_n_scenarios():
    r = rank_stability(PERFECT_SCORES)
    assert r.n_scenarios == 3


def test_rank_stability_empty_returns_nan():
    r = rank_stability({})
    assert math.isnan(r.kendalls_w)
    assert r.estimators == []


def test_rank_stability_mean_spearman_finite():
    r = rank_stability(PERFECT_SCORES)
    assert math.isfinite(r.mean_spearman)
    assert -1.0 <= r.mean_spearman <= 1.0
