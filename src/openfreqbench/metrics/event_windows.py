"""Score frequency estimates over half-open, event-relative time windows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np


@dataclass(frozen=True)
class Window:
    """A named interval [start_s, stop_s) relative to the event."""

    key: str
    start_s: float
    stop_s: float

    def __post_init__(self) -> None:
        if not self.key or not isinstance(self.key, str):
            raise ValueError("window key must be a nonempty string")
        if not np.isfinite(self.start_s) or not np.isfinite(self.stop_s):
            raise ValueError("window offsets must be finite")
        if self.start_s < 0 or self.stop_s <= self.start_s:
            raise ValueError("window offsets must satisfy 0 <= start_s < stop_s")


@dataclass(frozen=True)
class WindowScore:
    """Sample counts and error metrics for a window."""

    key: str
    status: Literal["ok", "incomplete", "no_reference", "invalid"]
    expected: int
    observed: int
    valid: int
    rmse_hz: float | None
    peak_hz: float | None


def _positive_finite(value: float, name: str) -> float:
    value = float(value)
    if not np.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def event_windows(nominal_hz: float) -> tuple[Window, ...]:
    """Return one-cycle, 100 ms and 150-500 ms windows in that order."""
    nominal_hz = _positive_finite(nominal_hz, "nominal_hz")
    return (
        Window("1cy", 0.0, 1.0 / nominal_hz),
        Window("100ms", 0.0, 0.1),
        Window("150-500ms", 0.15, 0.5),
    )


def _grid_ceiling(sample_position: float) -> int:
    """Ceil a sample position, snapping floating-point noise at integers."""
    if not np.isfinite(sample_position):
        raise ValueError("window sample positions must be finite")
    nearest = round(sample_position)
    tolerance = 4 * np.spacing(max(abs(sample_position), 1.0))
    if abs(sample_position - nearest) <= tolerance:
        return nearest
    return int(np.ceil(sample_position))


@dataclass(frozen=True)
class WindowSpan:
    """A reusable half-open interval in sample indices for one regular grid."""

    window: Window
    start: int
    stop: int

    @classmethod
    def resolve(cls, window: Window, fs_hz: float, event_s: float) -> WindowSpan:
        fs_hz = _positive_finite(fs_hz, "fs_hz")
        event_s = float(event_s)
        if not np.isfinite(event_s) or event_s < 0:
            raise ValueError("event_s must be finite and nonnegative")
        if not isinstance(window, Window):
            raise TypeError("window must be a Window")
        return cls(
            window,
            _grid_ceiling((event_s + window.start_s) * fs_hz),
            _grid_ceiling((event_s + window.stop_s) * fs_hz),
        )


def score_window(
    estimate_hz: Any,
    reference_hz: Any,
    *,
    valid: Any,
    fs_hz: float,
    event_s: float,
    window: Window,
) -> WindowScore:
    """Score samples on the regular grid t = index / fs_hz.

    Counts refer to grid points in the half-open interval. Observed counts
    points present in the arrays, and valid counts points with a true mask
    and finite estimate and reference. Metrics require a complete window.
    A missing reference may be represented by None or nonfinite values.
    """
    span = WindowSpan.resolve(window, fs_hz, event_s)
    estimate = np.asarray(estimate_hz, dtype=float)
    mask = np.asarray(valid)
    reference = None if reference_hz is None else np.asarray(reference_hz, dtype=float)
    if estimate.ndim != 1 or mask.ndim != 1 or mask.shape != estimate.shape:
        raise ValueError("estimate and valid must be equally shaped 1D arrays")
    if mask.dtype.kind != "b":
        raise ValueError("valid must be a boolean array")
    if reference is not None and (
        reference.ndim != 1 or reference.shape != estimate.shape
    ):
        raise ValueError("reference must have the same 1D shape as estimate")

    return score_span(span, estimate, reference, mask)


def score_span(
    span: WindowSpan,
    estimate: np.ndarray[Any, Any],
    reference: np.ndarray[Any, Any] | None,
    mask: np.ndarray[Any, Any],
) -> WindowScore:
    """Score aligned, validated arrays on an already resolved grid."""
    window, start, stop = span.window, span.start, span.stop
    expected = stop - start
    lo, hi = min(start, estimate.size), min(stop, estimate.size)
    observed = hi - lo
    selected = slice(lo, hi)
    ref = None if reference is None else reference[selected]
    good = mask[selected] & np.isfinite(estimate[selected])
    has_reference = False
    if ref is None:
        good[:] = False
    else:
        finite = np.isfinite(ref)
        good &= finite
        has_reference = bool(finite.all())
    n_valid = int(np.count_nonzero(good))

    def result(
        status: Literal["ok", "incomplete", "no_reference", "invalid"],
    ) -> WindowScore:
        return WindowScore(window.key, status, expected, observed, n_valid, None, None)

    if expected == 0 or observed != expected:
        return result("incomplete")
    if ref is None or not has_reference:
        return result("no_reference")
    if n_valid != expected:
        return result("invalid")
    error = estimate[selected] - ref
    return WindowScore(
        window.key,
        "ok",
        expected,
        observed,
        n_valid,
        float(np.sqrt((error**2).mean())),
        float(np.abs(error).max()),
    )
