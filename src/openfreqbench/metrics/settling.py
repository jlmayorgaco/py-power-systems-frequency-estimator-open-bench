"""Event-relative settling time with explicit right-censoring."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

SettlingReason = Literal[
    "confirmed",
    "no_valid_samples",
    "horizon_too_short",
    "not_settled_before_horizon",
]


@dataclass(frozen=True)
class SettlingResult:
    """M30 event response and observed horizon when settlement is unconfirmed."""

    settling_time_s: float | None
    settled: bool
    censored: bool
    observation_horizon_s: float
    hold_samples: int
    valid_samples_after_event: int
    invalid_samples_after_event: int
    reason: SettlingReason


def _vector(
    name: str,
    values: Sequence[float] | NDArray[np.float64],
) -> NDArray[np.float64]:
    result = np.asarray(values, dtype=np.float64)
    if result.ndim != 1 or result.size < 2:
        raise ValueError(
            f"{name} must be a one-dimensional vector with at least two samples",
        )
    return result


def measure_m30_settling(
    time_s: Sequence[float] | NDArray[np.float64],
    estimate_hz: Sequence[float] | NDArray[np.float64],
    reference_hz: Sequence[float] | NDArray[np.float64],
    valid: Sequence[bool] | NDArray[np.bool_],
    event_s: float,
    *,
    tolerance_hz: float = 0.03,
    hold_s: float = 0.01,
) -> SettlingResult:
    """Measure M30: first event-relative time within ±30 mHz for ``hold_s``.

    The tolerance and dwell time are configurable. Every sample in the dwell
    interval must have a valid mask and finite estimate/reference; invalid or
    out-of-band samples reset the candidate interval. If the recording ends
    before confirmation, the result is right-censored at the observed horizon.
    """
    time = _vector("time_s", time_s)
    estimate = _vector("estimate_hz", estimate_hz)
    reference = _vector("reference_hz", reference_hz)
    raw_valid = np.asarray(valid)
    if raw_valid.dtype.kind != "b":
        raise ValueError("valid must be a boolean vector")
    mask = raw_valid
    if (
        estimate.shape != time.shape
        or reference.shape != time.shape
        or mask.shape != time.shape
    ):
        raise ValueError(
            "Time, estimate, reference, and validity arrays must have matching shapes",
        )
    if not np.isfinite(time).all() or np.any(np.diff(time) <= 0):
        raise ValueError("time_s must be finite and strictly increasing")
    intervals = np.diff(time)
    sample_period = float(intervals[0])
    if not np.allclose(intervals, sample_period, rtol=0.0, atol=1e-12):
        raise ValueError("time_s must use a regular sample grid")
    if not np.isfinite(event_s) or event_s < time[0] or event_s > time[-1]:
        raise ValueError("event_s must be finite and within the observed time range")
    if not np.isfinite(tolerance_hz) or tolerance_hz <= 0:
        raise ValueError("tolerance_hz must be finite and positive")
    if not np.isfinite(hold_s) or hold_s <= 0:
        raise ValueError("hold_s must be finite and positive")

    fs_hz = 1.0 / sample_period
    hold_samples = max(1, int(np.ceil(hold_s * fs_hz - 1e-12)))
    start = int(np.searchsorted(time, event_s, side="left"))
    horizon = max(0.0, float(time[-1] - event_s))
    usable = mask & np.isfinite(estimate) & np.isfinite(reference)
    valid_count = int(np.count_nonzero(usable[start:]))
    invalid_count = int(time.size - start - valid_count)
    candidate_start: int | None = None
    consecutive = 0
    for index in range(start, time.size):
        if not usable[index]:
            candidate_start = None
            consecutive = 0
            continue
        if abs(float(estimate[index] - reference[index])) > tolerance_hz:
            candidate_start = None
            consecutive = 0
            continue
        if candidate_start is None:
            candidate_start = index
        consecutive += 1
        if consecutive >= hold_samples:
            return SettlingResult(
                float(time[candidate_start] - event_s),
                True,
                False,
                horizon,
                hold_samples,
                valid_count,
                invalid_count,
                "confirmed",
            )

    if valid_count == 0:
        reason: SettlingReason = "no_valid_samples"
    elif time.size - start < hold_samples:
        reason = "horizon_too_short"
    else:
        reason = "not_settled_before_horizon"
    return SettlingResult(
        None,
        False,
        True,
        horizon,
        hold_samples,
        valid_count,
        invalid_count,
        reason,
    )
