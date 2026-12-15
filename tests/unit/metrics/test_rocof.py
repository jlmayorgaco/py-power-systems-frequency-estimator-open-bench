"""Unit tests for openfreqbench.metrics.rocof.

Validation strategy
───────────────────
All accuracy tests use an analytical linear-ramp waveform:

    f(t) = f0 + alpha · t,   t ∈ [0, T)

For such a ramp the true ROCOF is exactly alpha Hz/s everywhere (except at
boundary artefacts from edge differencing, which are excluded from the
tolerance checks).

Sign convention: ``rocof_bias > 0`` means the estimator over-estimates.
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.metrics.rocof import (
    compute_rocof,
    compute_rocof_metrics,
    rocof_bias,
    rocof_mae,
    rocof_max_abs_error,
    rocof_rmse,
)

# ── analytical fixture ────────────────────────────────────────────────────────

FS = 1000.0  # Hz
T = 1.0  # s
F0 = 50.0  # Hz — nominal frequency
ALPHA = 2.5  # Hz/s — true ROCOF (ramp slope)

N = int(T * FS)
t = np.arange(N) / FS
F_RAMP = F0 + ALPHA * t  # analytical ramp
F_FLAT = np.full(N, F0)  # zero-ROCOF reference

# Interior slice to exclude two edge samples affected by boundary differencing
_INNER = slice(2, N - 2)

ATOL = 1e-9  # Hz/s — machine-precision tolerance on noiseless ramp


# ── compute_rocof ─────────────────────────────────────────────────────────────


def test_compute_rocof_ramp_interior_exact():
    """Central-difference ROCOF on a linear ramp must equal alpha in the interior."""
    roc = compute_rocof(F_RAMP, FS, smooth_w=1)
    assert roc.shape == F_RAMP.shape
    np.testing.assert_allclose(roc[_INNER], ALPHA, atol=ATOL)


def test_compute_rocof_flat_is_zero():
    """Zero-ROCOF on a flat frequency trace."""
    roc = compute_rocof(F_FLAT, FS, smooth_w=1)
    np.testing.assert_allclose(roc[_INNER], 0.0, atol=ATOL)


def test_compute_rocof_units():
    """ROCOF has units Hz/s: doubling fs doubles the output for same samples."""
    roc_1x = compute_rocof(F_RAMP, FS, smooth_w=1)
    roc_2x = compute_rocof(F_RAMP, 2.0 * FS, smooth_w=1)
    np.testing.assert_allclose(roc_2x[_INNER], 2.0 * roc_1x[_INNER], rtol=1e-12)


def test_compute_rocof_short_returns_empty():
    """Input shorter than 2 samples returns an empty array."""
    assert compute_rocof(np.array([60.0]), FS).size == 0
    assert compute_rocof(np.array([]), FS).size == 0


def test_compute_rocof_smoothing_does_not_break_ramp():
    """Moving-average pre-filter should not corrupt a linear ramp significantly."""
    roc = compute_rocof(F_RAMP, FS, smooth_w=5)
    # Edge effects are more pronounced with smoothing; check a tighter interior
    inner = slice(5, N - 5)
    np.testing.assert_allclose(roc[inner], ALPHA, atol=1e-6)


# ── rocof_rmse ────────────────────────────────────────────────────────────────


def test_rocof_rmse_identical_is_zero():
    """RMSE of identical ROCOF series is zero."""
    roc = compute_rocof(F_RAMP, FS)
    assert rocof_rmse(roc, roc) == pytest.approx(0.0, abs=ATOL)


def test_rocof_rmse_constant_offset():
    """RMSE equals the constant offset magnitude."""
    roc_true = compute_rocof(F_RAMP, FS)
    roc_est = roc_true + 0.3  # constant +0.3 Hz/s offset
    assert rocof_rmse(roc_est, roc_true) == pytest.approx(0.3, abs=ATOL)


def test_rocof_rmse_empty_is_nan():
    assert np.isnan(rocof_rmse(np.array([]), np.array([])))


def test_rocof_rmse_length_mismatch_uses_shorter():
    """RMSE must use the shorter of the two arrays, not crash."""
    a = np.ones(100) * 0.5
    b = np.ones(80) * 0.5
    assert rocof_rmse(a, b) == pytest.approx(0.0, abs=ATOL)


# ── rocof_mae ─────────────────────────────────────────────────────────────────


def test_rocof_mae_identical_is_zero():
    roc = compute_rocof(F_FLAT, FS)
    assert rocof_mae(roc, roc) == pytest.approx(0.0, abs=ATOL)


def test_rocof_mae_constant_offset():
    roc_true = np.zeros(200)
    roc_est = roc_true + 1.0
    assert rocof_mae(roc_est, roc_true) == pytest.approx(1.0, abs=ATOL)


def test_rocof_mae_empty_is_nan():
    assert np.isnan(rocof_mae(np.array([]), np.array([])))


# ── rocof_bias ────────────────────────────────────────────────────────────────


def test_rocof_bias_zero_for_identical():
    roc = compute_rocof(F_RAMP, FS)
    assert rocof_bias(roc, roc) == pytest.approx(0.0, abs=ATOL)


def test_rocof_bias_sign_positive_when_over():
    """Positive bias when estimator consistently over-estimates."""
    roc_true = np.zeros(200)
    roc_est = roc_true + 0.7
    assert rocof_bias(roc_est, roc_true) == pytest.approx(0.7, abs=ATOL)


def test_rocof_bias_sign_negative_when_under():
    """Negative bias when estimator consistently under-estimates."""
    roc_true = np.full(200, 2.0)
    roc_est = roc_true - 0.4
    assert rocof_bias(roc_est, roc_true) == pytest.approx(-0.4, abs=ATOL)


def test_rocof_bias_empty_is_nan():
    assert np.isnan(rocof_bias(np.array([]), np.array([])))


# ── rocof_max_abs_error ───────────────────────────────────────────────────────


def test_rocof_max_abs_identical_is_zero():
    roc = compute_rocof(F_RAMP, FS)
    assert rocof_max_abs_error(roc, roc) == pytest.approx(0.0, abs=ATOL)


def test_rocof_max_abs_picks_worst_sample():
    roc_true = np.zeros(100)
    roc_est = roc_true.copy()
    roc_est[50] = 3.7  # single spike
    assert rocof_max_abs_error(roc_est, roc_true) == pytest.approx(3.7, abs=ATOL)


def test_rocof_max_abs_empty_is_nan():
    assert np.isnan(rocof_max_abs_error(np.array([]), np.array([])))


# ── compute_rocof_metrics ─────────────────────────────────────────────────────


def test_compute_rocof_metrics_keys():
    """Dict must contain exactly the four documented keys."""
    result = compute_rocof_metrics(F_RAMP, F_RAMP, FS)
    assert set(result.keys()) == {
        "ROCOF_RMSE_HZS",
        "ROCOF_MAE_HZS",
        "ROCOF_BIAS_HZS",
        "ROCOF_MAX_ABS_HZS",
    }


def test_compute_rocof_metrics_identical_zero_error():
    """All error metrics are zero when est == true."""
    result = compute_rocof_metrics(F_RAMP, F_RAMP, FS)
    for key, val in result.items():
        assert val == pytest.approx(0.0, abs=ATOL), f"{key} not zero: {val}"


def test_compute_rocof_metrics_ramp_vs_flat():
    """Estimating a ramp as flat: ROCOF error ~ ALPHA Hz/s in steady state."""
    # f_est = flat (ROCOF=0), f_true = ramp (ROCOF=ALPHA)
    result = compute_rocof_metrics(F_FLAT, F_RAMP, FS)
    # Interior ROCOF error is ALPHA; RMSE/MAE/max should all ~ ALPHA
    # (edge effects widen tolerance slightly)
    assert result["ROCOF_RMSE_HZS"] == pytest.approx(ALPHA, rel=0.01)
    assert result["ROCOF_MAE_HZS"] == pytest.approx(ALPHA, rel=0.01)
    # Bias should be negative (under-estimating a positive ramp)
    assert result["ROCOF_BIAS_HZS"] < 0.0


def test_compute_rocof_metrics_returns_floats():
    """All values must be plain Python floats."""
    result = compute_rocof_metrics(F_RAMP, F_FLAT, FS)
    for key, val in result.items():
        assert isinstance(val, float), f"{key} is {type(val)}"
