"""Unit tests for stats/intervals.py (OFB-021).

Run-level bootstrap CI: one scalar value per Monte Carlo seed.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.stats.intervals import (
    bootstrap_ci,
    bootstrap_ci_all_metrics,
    bootstrap_ci_mean,
    bootstrap_ci_median,
)
from openfreqbench.stats.models import BootstrapCI

# ── helpers ───────────────────────────────────────────────────────────────────

RNG = np.random.default_rng(0)
N = 200
DATA_NORMAL = RNG.normal(loc=5.0, scale=1.0, size=N)


# ── bootstrap_ci_mean ─────────────────────────────────────────────────────────


def test_ci_mean_returns_bootrap_ci():
    ci = bootstrap_ci_mean(DATA_NORMAL, metric="RMSE_HZ")
    assert isinstance(ci, BootstrapCI)
    assert ci.statistic == "mean"
    assert ci.metric == "RMSE_HZ"


def test_ci_mean_contains_true_mean():
    """95% CI should contain the sample mean (not a statistical guarantee,
    but must hold for deterministic synthetic data with 200 samples)."""
    ci = bootstrap_ci_mean(DATA_NORMAL, level=95.0, rng_seed=42)
    sample_mean = float(np.mean(DATA_NORMAL))
    assert ci.lo <= sample_mean <= ci.hi


def test_ci_mean_lo_le_hi():
    ci = bootstrap_ci_mean(DATA_NORMAL)
    assert ci.lo <= ci.hi


def test_ci_mean_width_grows_with_level():
    ci90 = bootstrap_ci_mean(DATA_NORMAL, level=90.0, rng_seed=0)
    ci99 = bootstrap_ci_mean(DATA_NORMAL, level=99.0, rng_seed=0)
    assert (ci99.hi - ci99.lo) >= (ci90.hi - ci90.lo)


def test_ci_mean_nan_data_returns_nan():
    ci = bootstrap_ci_mean([float("nan"), float("nan")], metric="X")
    assert math.isnan(ci.lo) and math.isnan(ci.hi)
    assert ci.n_valid == 0


def test_ci_mean_single_value_lo_eq_hi():
    ci = bootstrap_ci_mean([3.7])
    assert ci.lo == pytest.approx(3.7)
    assert ci.hi == pytest.approx(3.7)
    assert ci.n_valid == 1


def test_ci_mean_n_valid_counts_finite():
    data = [1.0, 2.0, float("nan"), 3.0]
    ci = bootstrap_ci_mean(data)
    assert ci.n_valid == 3


def test_ci_mean_n_boot_stored():
    ci = bootstrap_ci_mean(DATA_NORMAL, n_boot=123)
    assert ci.n_boot == 123


def test_ci_invalid_level_raises():
    with pytest.raises(ValueError):
        bootstrap_ci_mean(DATA_NORMAL, level=0.0)
    with pytest.raises(ValueError):
        bootstrap_ci_mean(DATA_NORMAL, level=100.0)


def test_ci_invalid_n_boot_raises():
    with pytest.raises(ValueError):
        bootstrap_ci_mean(DATA_NORMAL, n_boot=0)


# ── bootstrap_ci_median ───────────────────────────────────────────────────────


def test_ci_median_statistic_field():
    ci = bootstrap_ci_median(DATA_NORMAL)
    assert ci.statistic == "median"


def test_ci_median_contains_sample_median():
    ci = bootstrap_ci_median(DATA_NORMAL, level=95.0, rng_seed=0)
    med = float(np.median(DATA_NORMAL))
    assert ci.lo <= med <= ci.hi


# ── bootstrap_ci (generic) ────────────────────────────────────────────────────


def test_bootstrap_ci_unknown_statistic_raises():
    with pytest.raises((ValueError, TypeError)):
        bootstrap_ci(DATA_NORMAL, statistic="variance")  # type: ignore[arg-type]


# ── bootstrap_ci_all_metrics ──────────────────────────────────────────────────


def test_bootstrap_ci_all_metrics_keys():
    runs = [
        {"RMSE_HZ": {"value": v}, "FE_MAX_MHZ": {"value": v * 2}}
        for v in RNG.uniform(0.001, 0.01, size=50)
    ]
    cis = bootstrap_ci_all_metrics(runs)
    assert set(cis.keys()) == {"RMSE_HZ", "FE_MAX_MHZ"}
    for ci in cis.values():
        assert isinstance(ci, BootstrapCI)
        assert ci.lo <= ci.hi


def test_bootstrap_ci_all_metrics_empty_runs():
    assert bootstrap_ci_all_metrics([]) == {}


def test_bootstrap_ci_all_metrics_subset():
    runs = [{"A": {"value": 1.0}, "B": {"value": 2.0}}]
    cis = bootstrap_ci_all_metrics(runs, metrics=["A"])
    assert list(cis.keys()) == ["A"]
