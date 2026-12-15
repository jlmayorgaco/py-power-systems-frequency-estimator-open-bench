"""Unit tests for stats/power.py (OFB-028)."""

from __future__ import annotations

import pytest

from openfreqbench.stats.power import (
    detectable_effect_size,
    n_runs_required,
    power_summary,
)

# ── n_runs_required ───────────────────────────────────────────────────────────


def test_n_runs_increases_with_smaller_effect():
    n_large = n_runs_required(0.8)
    n_small = n_runs_required(0.2)
    assert n_small > n_large


def test_n_runs_increases_with_higher_power():
    n_80 = n_runs_required(0.5, power=0.80)
    n_90 = n_runs_required(0.5, power=0.90)
    assert n_90 > n_80


def test_n_runs_increases_with_lower_alpha():
    n_05 = n_runs_required(0.5, alpha=0.05)
    n_01 = n_runs_required(0.5, alpha=0.01)
    assert n_01 > n_05


def test_n_runs_wilcoxon_larger_than_t_test():
    """Wilcoxon requires more runs than t-test (less efficient)."""
    n_t = n_runs_required(0.5, test="t_test")
    n_w = n_runs_required(0.5, test="wilcoxon")
    assert n_w >= n_t


def test_n_runs_returns_int():
    n = n_runs_required(0.5)
    assert isinstance(n, int)


def test_n_runs_at_least_2():
    n = n_runs_required(10.0)  # huge effect: minimal n
    assert n >= 2


def test_n_runs_known_value():
    """Cohen's formula: d=0.5, alpha=0.05, power=0.80, two-sided → ~64."""
    n = n_runs_required(0.5, alpha=0.05, power=0.80)
    assert 55 <= n <= 75  # ±15% around the textbook value of 64


def test_n_runs_invalid_d_raises():
    with pytest.raises(ValueError):
        n_runs_required(0.0)
    with pytest.raises(ValueError):
        n_runs_required(-0.5)


def test_n_runs_invalid_alpha_raises():
    with pytest.raises(ValueError):
        n_runs_required(0.5, alpha=0.0)
    with pytest.raises(ValueError):
        n_runs_required(0.5, alpha=1.0)


def test_n_runs_invalid_power_raises():
    with pytest.raises(ValueError):
        n_runs_required(0.5, power=0.0)
    with pytest.raises(ValueError):
        n_runs_required(0.5, power=1.0)


# ── detectable_effect_size ────────────────────────────────────────────────────


def test_detectable_d_is_float():
    d = detectable_effect_size(30)
    assert isinstance(d, float)


def test_detectable_d_decreases_with_more_runs():
    d_30 = detectable_effect_size(30)
    d_100 = detectable_effect_size(100)
    assert d_100 < d_30


def test_detectable_d_increases_with_lower_alpha():
    d_05 = detectable_effect_size(50, alpha=0.05)
    d_01 = detectable_effect_size(50, alpha=0.01)
    assert d_01 > d_05


def test_detectable_d_roundtrip():
    """n_runs_required and detectable_effect_size must be consistent."""
    d = 0.5
    n = n_runs_required(d, alpha=0.05, power=0.80)
    d_back = detectable_effect_size(n, alpha=0.05, power=0.80)
    # Round-trip should recover d within ceiling artefacts
    assert abs(d_back - d) < 0.05


def test_detectable_d_invalid_n_raises():
    with pytest.raises(ValueError):
        detectable_effect_size(1)
    with pytest.raises(ValueError):
        detectable_effect_size(0)


# ── power_summary ─────────────────────────────────────────────────────────────


def test_power_summary_keys():
    s = power_summary(50)
    assert "n_per_group" in s
    assert "min_detectable_d_80pct" in s
    assert "min_detectable_d_90pct" in s
    assert "power_by_d" in s


def test_power_summary_power_by_d_length():
    s = power_summary(50, effect_sizes_d=[0.2, 0.5, 0.8])
    assert len(s["power_by_d"]) == 3


def test_power_summary_large_effect_high_power():
    """A very large effect at n=100 should achieve near-perfect power."""
    s = power_summary(100, effect_sizes_d=[2.0])
    assert s["power_by_d"][0]["power"] > 0.99


def test_power_summary_small_effect_low_power_small_n():
    """A small effect at n=5 should have low power."""
    s = power_summary(5, effect_sizes_d=[0.2])
    assert s["power_by_d"][0]["power"] < 0.2


def test_power_summary_n_stored():
    s = power_summary(77)
    assert s["n_per_group"] == 77


def test_power_summary_80pct_leq_90pct():
    s = power_summary(50)
    assert s["min_detectable_d_80pct"] <= s["min_detectable_d_90pct"]
