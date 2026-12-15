"""Pointwise errors on aligned SI quantities with missing samples preserved."""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray


def _difference(a: ArrayLike, b: ArrayLike) -> NDArray[np.float64]:
    left, right = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if left.ndim and right.ndim and left.shape != right.shape:
        raise ValueError("Expected identical sample grids or a scalar")
    with np.errstate(invalid="ignore"):
        return np.asarray(
            np.where(np.isfinite(left) & np.isfinite(right), left - right, np.nan),
        )


def fe(estimate_hz: ArrayLike, true_hz: ArrayLike) -> NDArray[np.float64]:
    """Absolute frequency error in Hz, with scalar references allowed."""
    return np.asarray(np.abs(_difference(estimate_hz, true_hz)))


def tolerance_mask(errors: ArrayLike, tolerance: float) -> NDArray[np.bool_]:
    """Mark valid errors within the inclusive absolute tolerance."""
    if not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Expected a finite nonnegative tolerance")
    values = np.asarray(errors, dtype=float)
    return np.asarray(np.isfinite(values) & (np.abs(values) <= tolerance))


def rfe(estimate_hz_s: ArrayLike, true_hz_s: ArrayLike) -> NDArray[np.float64]:
    """Absolute RoCoF error in Hz/s between already aligned derivatives."""
    return np.asarray(np.abs(_difference(estimate_hz_s, true_hz_s)))


def tve(estimate: ArrayLike, reference: ArrayLike) -> NDArray[np.float64]:
    """Complex phasor error as percent. A zero reference has undefined TVE."""
    a, b = np.asarray(estimate, dtype=complex), np.asarray(reference, dtype=complex)
    if a.ndim and b.ndim and a.shape != b.shape:
        raise ValueError("Expected identical sample grids or a scalar")
    a, b = np.broadcast_arrays(a, b)
    valid = np.isfinite(a) & np.isfinite(b) & (b != 0)
    result = np.full(a.shape, np.nan, dtype=float)
    result[valid] = 100 * np.abs(a[valid] - b[valid]) / np.abs(b[valid])
    return result


def total_delay(t_delivery: ArrayLike, t_sim_mid: ArrayLike) -> NDArray[np.float64]:
    """Signed seconds from the reference midpoint to actual delivery."""
    return _difference(t_delivery, t_sim_mid)
