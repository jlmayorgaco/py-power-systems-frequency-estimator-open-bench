"""Unit tests for stats/hypothesis.py (OFB-022, OFB-025)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.stats.hypothesis import (
    correct_pvalues,
    kruskal_test,
    pairwise_wilcoxon,
    wilcoxon_test,
)
from openfreqbench.stats.models import HypothesisResult

scipy = pytest.importorskip("scipy", reason="scipy required for hypothesis tests")

RNG = np.random.default_rng(1)

# Two clearly separated groups
A_LOW = RNG.normal(loc=0.001, scale=0.0001, size=30)
A_HIGH = RNG.normal(loc=0.010, scale=0.0001, size=30)
A_SAME = RNG.normal(loc=0.001, scale=0.0001, size=30)


# ── wilcoxon_test ─────────────────────────────────────────────────────────────


def test_wilcoxon_returns_result():
    r = wilcoxon_test(A_LOW, A_HIGH)
    assert isinstance(r, HypothesisResult)
    assert r.test == "wilcoxon"


def test_wilcoxon_different_groups_significant():
    r = wilcoxon_test(A_LOW, A_HIGH, alpha=0.05)
    assert r.significant


def test_wilcoxon_identical_not_significant():
    r = wilcoxon_test(A_LOW, A_LOW, alpha=0.05)
    assert not r.significant


def test_wilcoxon_stores_metric_name():
    r = wilcoxon_test(A_LOW, A_HIGH, metric="RMSE_HZ")
    assert r.metric == "RMSE_HZ"


def test_wilcoxon_p_value_finite():
    r = wilcoxon_test(A_LOW, A_HIGH)
    assert math.isfinite(r.p_value)
    assert 0.0 <= r.p_value <= 1.0


def test_wilcoxon_too_few_samples():
    r = wilcoxon_test([0.1, 0.2], [0.1, 0.2])
    assert math.isnan(r.p_value)


def test_wilcoxon_n_samples_stored():
    r = wilcoxon_test(A_LOW, A_HIGH)
    assert r.n_samples[0] == len(A_LOW)


# ── kruskal_test ──────────────────────────────────────────────────────────────


def test_kruskal_returns_result():
    r = kruskal_test(A_LOW, A_HIGH, A_SAME)
    assert isinstance(r, HypothesisResult)
    assert r.test == "kruskal"


def test_kruskal_three_different_groups_significant():
    r = kruskal_test(A_LOW, A_HIGH, A_SAME)
    assert r.significant


def test_kruskal_identical_groups_not_significant():
    r = kruskal_test(A_LOW, A_LOW, A_LOW)
    assert not r.significant


def test_kruskal_too_few_groups():
    r = kruskal_test(np.array([]), np.array([]), alpha=0.05)
    assert math.isnan(r.p_value)


# ── correct_pvalues ───────────────────────────────────────────────────────────


def test_bonferroni_single_test():
    res = correct_pvalues([0.04], method="bonferroni", alpha=0.05)
    assert res["p_corrected"] == pytest.approx([0.04])  # 0.04 * 1 = 0.04
    assert res["reject"] == [True]


def test_bonferroni_multiplies_by_m():
    res = correct_pvalues([0.01, 0.02], method="bonferroni", alpha=0.05)
    assert res["p_corrected"] == pytest.approx([0.02, 0.04])


def test_bonferroni_caps_at_one():
    res = correct_pvalues([0.8, 0.9], method="bonferroni")
    for p in res["p_corrected"]:
        assert p <= 1.0


def test_holm_less_conservative_than_bonferroni():
    p = [0.01, 0.03, 0.05]
    bon = correct_pvalues(p, method="bonferroni", alpha=0.05)
    holm = correct_pvalues(p, method="holm", alpha=0.05)
    # Holm should reject at least as many as Bonferroni
    n_holm = sum(holm["reject"])
    n_bon = sum(bon["reject"])
    assert n_holm >= n_bon


def test_bh_fdr_rejects_weakest():
    """BH should not reject very large p-values."""
    p = [0.001, 0.01, 0.9, 0.95]
    res = correct_pvalues(p, method="bh", alpha=0.05)
    # Last two should not be rejected
    assert not res["reject"][2]
    assert not res["reject"][3]


def test_correct_pvalues_unknown_method_raises():
    with pytest.raises(ValueError):
        correct_pvalues([0.05], method="dunno")


def test_correct_pvalues_empty():
    res = correct_pvalues([], method="bonferroni")
    assert res["n_tests"] == 0
    assert res["p_corrected"] == []


def test_correct_pvalues_n_tests():
    res = correct_pvalues([0.1, 0.2, 0.3], method="holm")
    assert res["n_tests"] == 3


# ── pairwise_wilcoxon ─────────────────────────────────────────────────────────


def test_pairwise_wilcoxon_n_pairs():
    groups = {"A": A_LOW, "B": A_HIGH, "C": A_SAME}
    results = pairwise_wilcoxon(groups, metric="RMSE_HZ")
    assert len(results) == 3  # C(3,2) = 3 pairs


def test_pairwise_wilcoxon_has_corrected_p():
    groups = {"A": A_LOW, "B": A_HIGH}
    results = pairwise_wilcoxon(groups)
    assert "p_corrected" in results[0]
    assert "p_raw" in results[0]


def test_pairwise_wilcoxon_corrected_geq_raw():
    """Holm correction can only increase (or equal) p-values."""
    groups = {"A": A_LOW, "B": A_HIGH, "C": A_SAME}
    results = pairwise_wilcoxon(groups, correction="holm")
    for r in results:
        if math.isfinite(r["p_raw"]) and math.isfinite(r["p_corrected"]):
            assert r["p_corrected"] >= r["p_raw"] - 1e-12


def test_pairwise_wilcoxon_reports_effect_sizes():
    """Effect sizes must appear alongside significance results (OFB-023)."""
    groups = {"A": A_LOW, "B": A_HIGH}
    results = pairwise_wilcoxon(groups, metric="RMSE_HZ")
    r = results[0]
    assert "cohens_d" in r
    assert "rank_biserial_r" in r
    assert "effect_interpretation" in r
    assert math.isfinite(r["cohens_d"])
    assert math.isfinite(r["rank_biserial_r"])
    assert r["effect_interpretation"] in {"negligible", "small", "medium", "large"}
