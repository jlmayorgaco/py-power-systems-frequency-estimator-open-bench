"""Unit tests for stats/effect_sizes.py (OFB-023)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.stats.effect_sizes import (
    cohens_d,
    compute_effect_sizes,
    rank_biserial_r,
)
from openfreqbench.stats.models import EffectSizeResult

RNG = np.random.default_rng(2)

A_LOW = RNG.normal(loc=0.001, scale=0.0005, size=50)
A_HIGH = RNG.normal(loc=0.010, scale=0.0005, size=50)
A_SAME = RNG.normal(loc=0.001, scale=0.0005, size=50)


# ── cohens_d ──────────────────────────────────────────────────────────────────


def test_cohens_d_identical_is_nan():
    """Pooled SD is zero → undefined → nan."""
    a = np.full(20, 5.0)
    assert math.isnan(cohens_d(a, a))


def test_cohens_d_sign_positive_when_a_larger():
    d = cohens_d(A_HIGH, A_LOW)
    assert d > 0.0


def test_cohens_d_sign_negative_when_a_smaller():
    d = cohens_d(A_LOW, A_HIGH)
    assert d < 0.0


def test_cohens_d_antisymmetric():
    d_ab = cohens_d(A_HIGH, A_LOW)
    d_ba = cohens_d(A_LOW, A_HIGH)
    assert d_ab == pytest.approx(-d_ba, abs=1e-10)


def test_cohens_d_large_separation():
    """Groups separated by 10sigma should give |d| >> 1."""
    d = cohens_d(A_HIGH, A_LOW)
    assert abs(d) > 5.0


def test_cohens_d_small_separation_near_zero():
    d = cohens_d(A_LOW, A_SAME)
    assert abs(d) < 2.0


def test_cohens_d_insufficient_data_returns_nan():
    assert math.isnan(cohens_d([1.0], [2.0]))
    assert math.isnan(cohens_d([], []))


# ── rank_biserial_r ───────────────────────────────────────────────────────────


def test_rank_biserial_range():
    r = rank_biserial_r(A_HIGH, A_LOW)
    assert -1.0 <= r <= 1.0


def test_rank_biserial_positive_when_a_dominates():
    r = rank_biserial_r(A_HIGH, A_LOW)
    assert r > 0.9


def test_rank_biserial_negative_when_b_dominates():
    r = rank_biserial_r(A_LOW, A_HIGH)
    assert r < -0.9


def test_rank_biserial_antisymmetric():
    r_ab = rank_biserial_r(A_HIGH, A_LOW)
    r_ba = rank_biserial_r(A_LOW, A_HIGH)
    assert r_ab == pytest.approx(-r_ba, abs=1e-10)


def test_rank_biserial_equal_groups_near_zero():
    """Groups from the same distribution: r ≈ 0 on average."""
    rng = np.random.default_rng(99)
    a = rng.normal(0, 1, 200)
    b = rng.normal(0, 1, 200)
    r = rank_biserial_r(a, b)
    assert abs(r) < 0.2


def test_rank_biserial_empty_returns_nan():
    assert math.isnan(rank_biserial_r([], [1.0, 2.0]))


# ── compute_effect_sizes ──────────────────────────────────────────────────────


def test_compute_effect_sizes_returns_result():
    es = compute_effect_sizes(A_HIGH, A_LOW, metric="RMSE_HZ")
    assert isinstance(es, EffectSizeResult)
    assert es.metric == "RMSE_HZ"


def test_compute_effect_sizes_n_a_n_b():
    es = compute_effect_sizes(A_HIGH, A_LOW)
    assert es.n_a == len(A_HIGH)
    assert es.n_b == len(A_LOW)


def test_compute_effect_sizes_interpretation_large():
    es = compute_effect_sizes(A_HIGH, A_LOW)
    assert es.interpretation == "large"


def test_compute_effect_sizes_interpretation_negligible():
    # Groups overlap heavily: d ≈ 0.05 / 1.0 = 0.05 < 0.2 → negligible
    rng = np.random.default_rng(99)
    a = rng.normal(loc=5.00, scale=1.0, size=200)
    b = rng.normal(loc=5.05, scale=1.0, size=200)
    es = compute_effect_sizes(a, b)
    assert es.interpretation == "negligible"


def test_compute_effect_sizes_both_metrics_present():
    es = compute_effect_sizes(A_HIGH, A_LOW)
    assert math.isfinite(es.cohens_d)
    assert math.isfinite(es.rank_biserial_r)
