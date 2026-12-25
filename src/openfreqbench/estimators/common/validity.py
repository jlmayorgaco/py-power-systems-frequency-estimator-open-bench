"""Opt-in validity policies shared by the window methods of #304 and #312."""

from __future__ import annotations

from collections import deque
import math
from typing import Any

import numpy as np

POLICIES = ("legacy-v1", "in-band-v1", "explained-refill-v2")

# Selected on the calibration records of docs/next/protocols/energy312-v2.json: one
# grid step above the smallest value that rejects every record without a tone.
MIN_EXPLAINED_RATIO = 0.2


def requires_in_band(config: dict[str, Any], method: str) -> bool:
    """Return whether ``validity_policy`` needs an in-band estimate.

    "legacy-v1" (default) keeps the published mask. "in-band-v1" reports
    ``valid=False`` while the method has no in-band estimate of its own.
    "explained-refill-v2" adds the conditions of ``FrameSupport``. The delivered
    frequency is the same finite value under every policy.
    """
    policy = config.get("validity_policy", "legacy-v1")
    if policy not in POLICIES:
        raise ValueError(f"Unknown {method} validity_policy: {policy!r}")
    return bool(policy != "legacy-v1")


def oscillates(samples: deque[float] | np.ndarray[Any, Any]) -> bool:
    """Return False for a constant window (silence, DC) or non-finite input.

    The test is exact. An amplitude threshold would need the voltage scale,
    which the estimators do not know.
    """
    return bool(0.0 < np.ptp(np.asarray(samples, dtype=float)) < np.inf)


def explained_ratio(
    samples: deque[float] | np.ndarray[Any, Any],
    frequency_hz: float,
    fs_hz: float,
    window: np.ndarray[Any, Any] | None = None,
) -> float:
    """Return the share of the window energy that one tone explains.

    Least-squares fit of a cosine and a sine at ``frequency_hz``, all multiplied
    by ``window`` (rectangular if None). The mean is not removed, so an offset
    counts as unexplained energy. Scaling by the largest magnitude makes the
    result independent of the voltage unit. Silent or non-finite input gives 0.
    """
    y = np.asarray(samples, dtype=float)
    peak = float(np.max(np.abs(y)))
    if not 0.0 < peak < math.inf:
        return 0.0
    phase = 2.0 * np.pi * frequency_hz / fs_hz * np.arange(len(y))
    y, cos, sin = y / peak, np.cos(phase), np.sin(phase)
    if window is not None:
        y, cos, sin = y * window, cos * window, sin * window
    cc, ss, cs = float(cos @ cos), float(sin @ sin), float(cos @ sin)
    c, s, total = float(y @ cos), float(y @ sin), float(y @ y)
    gram = (cc * ss - cs * cs) * total
    if not gram > 0.0:
        return 0.0
    return (ss * c * c - 2.0 * cs * c * s + cc * s * s) / gram


class FrameSupport:
    """State of "explained-refill-v2": refilled support and explained energy.

    ``support`` is the number of samples that one estimate depends on. A
    non-finite sample, or a run of ``window`` identical samples, empties it.
    """

    def __init__(self, window: int, support: int) -> None:
        self._window = window
        self._support = support
        self._last = math.nan
        self._equal = 0
        self._usable = 0

    def push(self, voltage: float) -> bool:
        """Count one sample and return whether the support is full again."""
        self._equal = self._equal + 1 if voltage == self._last else 1
        self._last = voltage
        if math.isfinite(voltage) and self._equal < self._window:
            self._usable += 1
        else:
            self._usable = 0
        return self._usable >= self._support

    def explains(
        self,
        samples: deque[float] | np.ndarray[Any, Any],
        frequency_hz: float,
        fs_hz: float,
        window: np.ndarray[Any, Any] | None = None,
    ) -> bool:
        """Return whether one tone explains enough of the analysed window."""
        ratio = explained_ratio(samples, frequency_hz, fs_hz, window)
        return ratio >= MIN_EXPLAINED_RATIO


def frame_support(
    config: dict[str, Any],
    window: int,
    support: int | None = None,
) -> FrameSupport | None:
    """Return the state of "explained-refill-v2", or None for other policies."""
    if config.get("validity_policy") != "explained-refill-v2":
        return None
    return FrameSupport(window, window if support is None else support)
