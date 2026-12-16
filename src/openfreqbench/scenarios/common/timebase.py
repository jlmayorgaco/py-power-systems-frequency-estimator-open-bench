"""Time array generation utilities."""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def make_time(
    fs_hz: float,
    T_s: float,
    *,
    max_hz: float | None = None,
) -> np.ndarray[Any, Any]:
    """Return sample times in seconds for a feasible, half-open record."""
    if not math.isfinite(fs_hz) or fs_hz <= 0:
        raise ValueError("fs_hz must be finite and positive")
    if not math.isfinite(T_s * fs_hz) or round(T_s * fs_hz) < 2:
        raise ValueError("T_s and fs_hz must yield at least two samples")
    if max_hz is not None and not 0 < max_hz < fs_hz / 2:
        raise ValueError("Signal frequency must be positive and below fs_hz / 2")
    n = round(T_s * fs_hz)
    return np.arange(n, dtype=float) / float(fs_hz)


def check_seed(seed: int) -> None:
    """Use the seed range shared by NumPy's legacy and current generators."""
    if (
        isinstance(seed, bool)
        or not isinstance(seed, int | np.integer)
        or not 0 <= seed < 2**32
    ):
        raise ValueError("seed must be an integer in [0, 2**32)")
