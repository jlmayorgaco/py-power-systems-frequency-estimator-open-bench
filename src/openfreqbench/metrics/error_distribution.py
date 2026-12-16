"""Signed error distribution and absolute-error tail metrics for one window."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from openfreqbench.metrics.event_windows import Window, WindowSpan

DistributionStatus = Literal[
    "ok",
    "partial",
    "incomplete",
    "insufficient",
    "no_reference",
]


@dataclass(frozen=True)
class ErrorDistribution:
    """Statistics plus exact sample indices and errors that entered the calculation."""

    window_key: str
    expected: int
    observed: int
    reference_finite: int
    valid: int
    invalid: int
    sample_indices: NDArray[np.int64]
    errors_hz: NDArray[np.float64]
    bias_hz: float | None
    abs_p95_hz: float | None
    abs_p99_hz: float | None
    abs_p995_hz: float | None
    abs_max_hz: float | None
    cvar_level: float
    cvar_abs_hz: float | None
    cvar_tail_count: int
    min_samples: int
    status: DistributionStatus


def summarize_error_distribution(
    estimate_hz: Sequence[float] | NDArray[np.float64],
    reference_hz: Sequence[float] | NDArray[np.float64] | None,
    valid: Sequence[bool] | NDArray[np.bool_],
    *,
    fs_hz: float,
    event_s: float,
    window: Window,
    cvar_level: float = 95.0,
    min_samples: int = 2,
) -> ErrorDistribution:
    """Summarize estimate-minus-reference error in an event-relative window.

    Percentiles use NumPy's linear interpolation (matching ``aggregate.py``).
    CVaR averages all absolute errors greater than or equal to the empirical
    percentile cutoff; ties at that cutoff are all included in the tail.
    """
    estimate = np.asarray(estimate_hz, dtype=np.float64)
    mask = np.asarray(valid)
    reference = (
        None if reference_hz is None else np.asarray(reference_hz, dtype=np.float64)
    )
    if estimate.ndim != 1 or mask.shape != estimate.shape or mask.ndim != 1:
        raise ValueError("estimate and valid must be matching one-dimensional arrays")
    if mask.dtype.kind != "b":
        raise ValueError("valid must be a boolean array")
    if reference is not None and (
        reference.ndim != 1 or reference.shape != estimate.shape
    ):
        raise ValueError("reference must match estimate shape")
    if type(min_samples) is not int or min_samples < 1:
        raise ValueError("min_samples must be a positive integer")
    if not np.isfinite(cvar_level) or not 0 <= cvar_level < 100:
        raise ValueError("cvar_level must be finite and in [0, 100)")

    span = WindowSpan.resolve(window, fs_hz, event_s)
    lo = min(span.start, estimate.size)
    hi = min(span.stop, estimate.size)
    observed = max(0, hi - lo)
    selected = slice(lo, hi)
    estimate_window = estimate[selected]
    mask_window = mask[selected]
    ref_window = None if reference is None else reference[selected]
    finite_reference = (
        np.zeros(observed, dtype=bool)
        if ref_window is None
        else np.isfinite(ref_window)
    )
    reference_count = int(np.count_nonzero(finite_reference))
    if ref_window is None:
        errors = np.array([], dtype=np.float64)
        indices = np.array([], dtype=np.int64)
    else:
        usable = mask_window & finite_reference & np.isfinite(estimate_window)
        indices = np.flatnonzero(usable).astype(np.int64) + lo
        errors = estimate_window[usable] - ref_window[usable]

    count = int(errors.size)
    invalid = observed - count
    if reference_count == 0:
        status: DistributionStatus = "no_reference"
    elif count < min_samples:
        status = "insufficient"
    elif observed < span.stop - span.start:
        status = "incomplete"
    elif count < span.stop - span.start:
        status = "partial"
    else:
        status = "ok"

    if count < min_samples:
        bias = p95 = p99 = p995 = maximum = cvar = None
        tail_count = 0
    else:
        absolute = np.abs(errors)
        bias = float(np.mean(errors))
        p95, p99, p995 = (
            float(value) for value in np.percentile(absolute, (95, 99, 99.5))
        )
        maximum = float(np.max(absolute))
        cutoff = float(np.percentile(absolute, cvar_level))
        tail = absolute[absolute >= cutoff]
        tail_count = int(tail.size)
        cvar = float(np.mean(tail))

    indices.setflags(write=False)
    errors.setflags(write=False)
    return ErrorDistribution(
        window.key,
        span.stop - span.start,
        observed,
        reference_count,
        count,
        invalid,
        indices,
        errors,
        bias,
        p95,
        p99,
        p995,
        maximum,
        float(cvar_level),
        cvar,
        tail_count,
        min_samples,
        status,
    )
