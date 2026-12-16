"""Time array generation utilities."""

from __future__ import annotations

from typing import Any

import numpy as np


def make_time(fs_hz: float, T_s: float) -> np.ndarray[Any, Any]:
    """Return evenly-spaced time array [0, T_s) at fs_hz rate."""
    n = max(2, round(T_s * fs_hz))
    return np.arange(n, dtype=float) / float(fs_hz)
