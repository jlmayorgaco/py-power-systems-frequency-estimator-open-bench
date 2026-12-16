"""
openfreqbench/metrics/rocof.py

ROCOF (Rate of Change of Frequency) estimation and error metrics.

Design
──────
``compute_rocof`` uses numpy's central-difference gradient (``np.gradient``)
rather than ``np.diff``.  Central differences preserve array length and are
exact to machine precision on piecewise-linear signals, making unit tests
against analytical ramps straightforward.

``smooth_w`` controls the optional moving-average pre-filter width (samples).
The default of 1 (no smoothing) is intentional: callers that want noise
suppression should pass an explicit width.  The ``frequency.py`` helper
``rocof_series`` applies a moving-average + ``np.diff`` and returns length
n - 1; this module is the canonical, numerically clean replacement.

All functions accept array-like inputs and return scalars or arrays.
"""

from __future__ import annotations

from typing import Any

import numpy as np

# ── helpers ───────────────────────────────────────────────────────────────────


def _to_1d(x: Any) -> np.ndarray[Any, Any]:
    return np.asarray(x, dtype=float).reshape(-1)


def _moving_average(a: np.ndarray[Any, Any], w: int) -> np.ndarray[Any, Any]:
    """Uniform moving average with edge handling via 'same' convolution."""
    if w <= 1 or a.size == 0:
        return np.asarray(a.copy())
    kernel = np.ones(w, dtype=float) / float(w)
    return np.convolve(a, kernel, mode="same")


# ── ROCOF estimation ──────────────────────────────────────────────────────────


def compute_rocof(f: Any, fs: float, smooth_w: int = 1) -> np.ndarray[Any, Any]:
    """Compute the ROCOF series (Hz/s) from a frequency series.

    Uses ``np.gradient`` (second-order central differences) on the optionally
    pre-smoothed frequency array.  The result has the *same length* as ``f``.

    Args:
        f:        Frequency time-series in Hz.
        fs:       Sampling frequency in Hz.
        smooth_w: Moving-average window length (samples).  ``1`` = no smoothing.

    Returns:
        ROCOF array (Hz/s), same length as ``f``.  Empty array if ``f`` is
        shorter than 2 samples.
    """
    a = _to_1d(f)
    if a.size < 2:
        return np.array([], dtype=float)
    smoothed = _moving_average(a, smooth_w)
    return np.asarray(np.gradient(smoothed) * float(fs))


# ── pointwise error metrics ───────────────────────────────────────────────────


def _aligned_errors(
    rocof_est: np.ndarray[Any, Any],
    rocof_true: np.ndarray[Any, Any],
) -> np.ndarray[Any, Any]:
    """Return the signed error array trimmed to the shorter length."""
    n = min(rocof_est.size, rocof_true.size)
    if n == 0:
        return np.array([], dtype=float)
    return np.asarray(rocof_est[:n] - rocof_true[:n])


def rocof_rmse(rocof_est: Any, rocof_true: Any) -> float:
    """Root-mean-square ROCOF error (Hz/s)."""
    err = _aligned_errors(_to_1d(rocof_est), _to_1d(rocof_true))
    if err.size == 0:
        return float("nan")
    finite = err[np.isfinite(err)]
    return float(np.sqrt(np.mean(finite**2))) if finite.size else float("nan")


def rocof_mae(rocof_est: Any, rocof_true: Any) -> float:
    """Mean absolute ROCOF error (Hz/s)."""
    err = _aligned_errors(_to_1d(rocof_est), _to_1d(rocof_true))
    if err.size == 0:
        return float("nan")
    finite = err[np.isfinite(err)]
    return float(np.mean(np.abs(finite))) if finite.size else float("nan")


def rocof_bias(rocof_est: Any, rocof_true: Any) -> float:
    """Mean signed ROCOF error (Hz/s).  Positive = estimator over-estimates."""
    err = _aligned_errors(_to_1d(rocof_est), _to_1d(rocof_true))
    if err.size == 0:
        return float("nan")
    finite = err[np.isfinite(err)]
    return float(np.mean(finite)) if finite.size else float("nan")


def rocof_max_abs_error(rocof_est: Any, rocof_true: Any) -> float:
    """Maximum absolute ROCOF error (Hz/s)."""
    err = _aligned_errors(_to_1d(rocof_est), _to_1d(rocof_true))
    if err.size == 0:
        return float("nan")
    finite = err[np.isfinite(err)]
    return float(np.max(np.abs(finite))) if finite.size else float("nan")


# ── aggregate dict ────────────────────────────────────────────────────────────


def compute_rocof_metrics(
    f_est: Any,
    f_true: Any,
    fs: float,
    smooth_w: int = 1,
) -> dict[str, float]:
    """Compute all ROCOF error metrics and return a flat dict.

    Args:
        f_est:    Estimated frequency series (Hz).
        f_true:   True/reference frequency series (Hz).
        fs:       Sampling frequency (Hz).
        smooth_w: Moving-average window applied before differentiating.

    Returns:
        Dict with keys:
          ``ROCOF_RMSE_HZS``, ``ROCOF_MAE_HZS``, ``ROCOF_BIAS_HZS``,
          ``ROCOF_MAX_ABS_HZS``.
        All values are floats (``nan`` if insufficient data).
    """
    roc_est = compute_rocof(f_est, fs, smooth_w)
    roc_true = compute_rocof(f_true, fs, smooth_w)
    return {
        "ROCOF_RMSE_HZS": rocof_rmse(roc_est, roc_true),
        "ROCOF_MAE_HZS": rocof_mae(roc_est, roc_true),
        "ROCOF_BIAS_HZS": rocof_bias(roc_est, roc_true),
        "ROCOF_MAX_ABS_HZS": rocof_max_abs_error(roc_est, roc_true),
    }
