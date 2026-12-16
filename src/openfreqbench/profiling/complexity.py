"""Measured TTE versus input-size complexity calibration primitives."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
import math
from typing import Literal

import numpy as np

ProfileSource = Literal["measured", "synthetic"]


@dataclass(frozen=True)
class ComplexityFit:
    """OLS line fit with explicit provenance and nanosecond units."""

    estimator: str
    slope_ns_per_sample: float
    intercept_ns: float
    r_squared: float
    n_observations: int
    n_unique_sizes: int
    source: ProfileSource
    tte_unit: str = "ns"

    def as_dict(self) -> dict[str, str | int | float]:
        return asdict(self)


def fit_complexity(
    input_size: Sequence[int | float],
    tte_ns: Sequence[int | float],
    *,
    estimator: str,
    source: ProfileSource,
) -> ComplexityFit:
    """Fit ``TTE_ns = slope * N + intercept`` without mixing profile types.

    ``source`` is mandatory so synthetic emulation samples remain visibly
    synthetic in exported results and cannot be mistaken for measured runtime.
    At least two distinct positive input sizes are required.
    """
    if not isinstance(estimator, str) or not estimator.strip():
        raise ValueError("estimator must be a nonempty label")
    if source not in ("measured", "synthetic"):
        raise ValueError("source must be 'measured' or 'synthetic'")
    x = np.asarray(input_size, dtype=np.float64)
    y = np.asarray(tte_ns, dtype=np.float64)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or x.size < 2:
        raise ValueError(
            "input_size and tte_ns must be matching 1D vectors of length >= 2",
        )
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError("input_size and tte_ns must contain only finite values")
    if np.any(x <= 0):
        raise ValueError("input sizes must be positive")
    if np.any(y < 0):
        raise ValueError("TTE values must be nonnegative nanoseconds")
    unique_sizes = np.unique(x)
    if unique_sizes.size < 2:
        raise ValueError(
            "at least two distinct input sizes are required for calibration",
        )

    center = float(np.mean(x))
    centered_x = x - center
    slope = float(
        np.dot(centered_x, y - float(np.mean(y))) / np.dot(centered_x, centered_x),
    )
    intercept = float(np.mean(y) - slope * center)
    residual = y - (slope * x + intercept)
    total = y - float(np.mean(y))
    total_ss = float(np.dot(total, total))
    residual_ss = float(np.dot(residual, residual))
    r_squared = (
        1.0
        if total_ss == 0 and residual_ss == 0
        else (0.0 if total_ss == 0 else 1.0 - residual_ss / total_ss)
    )
    if not all(math.isfinite(value) for value in (slope, intercept, r_squared)):
        raise ValueError("fit produced non-finite coefficients")
    return ComplexityFit(
        estimator.strip(),
        slope,
        intercept,
        r_squared,
        int(x.size),
        int(unique_sizes.size),
        source,
    )


def fit_complexity_groups(
    groups: Mapping[str, tuple[Sequence[int | float], Sequence[int | float]]],
    *,
    source: ProfileSource,
) -> dict[str, dict[str, str | int | float]]:
    """Fit independent estimator groups, preserving each estimator's row."""
    if not groups:
        raise ValueError("at least one estimator group is required")
    return {
        name: fit_complexity(sizes, tte, estimator=name, source=source).as_dict()
        for name, (sizes, tte) in groups.items()
    }
