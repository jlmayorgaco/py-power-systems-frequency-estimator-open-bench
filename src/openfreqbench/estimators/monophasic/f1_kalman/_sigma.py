"""Common phase/frequency prediction and scalar measurement for two-state filters."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

Array = np.ndarray[Any, Any]


def sigma_update(
    points: Array,
    mean_weights: Array,
    covariance_weights: Array,
    period: float,
    amplitude: float,
    process_std: float,
    variance: float,
    sample: float,
) -> tuple[Array, Array]:
    """Consume fresh point rows in place, retaining the scalar kernel's summation order."""
    points[:, 0] += period * points[:, 1]
    mean = mean_weights @ points
    dx = points - mean
    # Contract over points only after forming each outer product.
    weights = covariance_weights[:, None]
    cov = (weights[:, :, None] * (dx[:, :, None] * dx[:, None, :])).sum(axis=0)
    cov[1, 1] += process_std**2

    z = np.array([amplitude * math.sin(phase) for phase in points[:, 0]])
    z_mean = mean_weights @ z
    dz = z - z_mean
    innovation = (covariance_weights * dz * dz).sum() + variance
    cross = (weights * dx * dz[:, None]).sum(axis=0)
    gain = np.zeros(2) if abs(innovation) < 1e-12 else cross / innovation
    return mean + gain * (sample - z_mean), cov - np.outer(gain, gain) * innovation
