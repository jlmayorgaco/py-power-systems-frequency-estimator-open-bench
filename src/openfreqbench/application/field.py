"""Midpoint agreement on one PMU reporting stream, field protocol v1."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from itertools import pairwise
import math
from typing import Any, Protocol

import numpy as np


class Observation(Protocol):
    @property
    def timestamp(self) -> datetime: ...

    @property
    def angle_deg(self) -> float: ...

    @property
    def frequency_hz(self) -> float: ...


STEP = timedelta(milliseconds=20)
NOMINAL = 50.0


def phase_estimates(
    angles: Sequence[float],
    *,
    nominal_hz: float = NOMINAL,
    report_rate_hz: int = 50,
) -> tuple[float, float]:
    """Estimate frequency from six consecutive voltage phases.

    Parameters
    ----------
    angles
        Degrees in a frame rotating at the nominal frequency.
    nominal_hz, report_rate_hz
        Rotation frequency and uniform phase reporting rate in Hz.

    Returns
    -------
    tuple[float, float]
        Increment and interpolated five-frame slope in Hz at the midpoint
        between frames three and four. A half-turn has no unique direction.
    """
    if len(angles) != 6:
        raise ValueError("Expected six consecutive phase angles")
    if report_rate_hz <= 0 or not math.isfinite(report_rate_hz):
        raise ValueError("Expected a finite positive reporting rate")
    if nominal_hz <= 0 or not math.isfinite(nominal_hz):
        raise ValueError("Expected a finite positive nominal frequency")
    delta = [math.remainder(b - a, 360) for a, b in pairwise(angles)]
    if any(abs(d) == 180 for d in delta):
        raise ValueError("Ambiguous half-turn in phase measurements")
    # Each five-point OLS slope has weights [2,3,3,2]/10 on first differences.
    # Interpolating two adjacent slopes puts both estimates at the same instant.
    slope = math.fsum(d * w for d, w in zip(delta, (2, 5, 6, 5, 2))) / 20
    scale = 360 / report_rate_hz
    return nominal_hz + delta[2] / scale, nominal_hz + slope / scale


def residual_stats(residuals: list[float], age_ms: float) -> dict[str, float]:
    """Summarize signed estimate-minus-comparator differences from Hz in mHz."""
    mhz = np.asarray(residuals) * 1000
    return {
        "measurement_age_ms": age_ms,
        "bias_mhz": float(np.mean(mhz)),
        "mae_mhz": float(np.mean(np.abs(mhz))),
        "rms_mhz": float(np.sqrt(np.mean(mhz**2))),
        "p95_abs_mhz": float(np.percentile(np.abs(mhz), 95)),
    }


def agreement(frames: Iterable[Observation]) -> dict[str, Any]:
    """Score contiguous windows only. Include all gap and edge exclusions."""
    history: deque[Observation] = deque(maxlen=6)
    first: list[float] = []
    second: list[float] = []
    gaps = missing = count = 0
    for frame in frames:
        count += 1
        if history:
            elapsed = frame.timestamp - history[-1].timestamp
            steps, remainder = divmod(elapsed, STEP)
            if remainder or steps < 1:
                raise ValueError("Expected increasing times on a 20 ms grid")
            if steps > 1:
                gaps += 1
                missing += steps - 1
                history.clear()
        history.append(frame)
        if len(history) < 6:
            continue
        increment, slope = phase_estimates([f.angle_deg for f in history])
        comparator = (history[2].frequency_hz + history[3].frequency_hz) / 2
        first.append(increment - comparator)
        second.append(slope - comparator)
    if not first:
        raise ValueError("Need at least six consecutive 20 ms reports")
    return {
        "schema": "ofb-field-agreement-v1",
        "nominal_hz": NOMINAL,
        "report_rate_hz": 50,
        "channel": "VA:Angle group 1 (degrees)",
        "comparator": "Reported Frequency (Hz), interpolated at midpoint",
        "frames": count,
        "missing_frames": missing,
        "gap_count": gaps,
        "boundary_midpoints": 4,
        "gap_excluded_midpoints": count + missing - 5 - len(first),
        "pairs": len(first),
        "methods": {
            "increment": residual_stats(first, 10),
            "slope5": residual_stats(second, 50),
        },
    }
