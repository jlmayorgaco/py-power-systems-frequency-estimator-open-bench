"""Frequency-only and direct ROCOF screens. IEC/IEEE 60255-118-1:2018, tables 3, 6, 7."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

EDITION = "IEC/IEEE 60255-118-1:2018"
SCHEMA = "ofb-iec-frequency-screen-v1"


@dataclass(frozen=True)
class Profile:
    """One report per nominal cycle. Other reporting rates require different rules."""

    nominal_hz: int
    pmu_class: str

    def __post_init__(self) -> None:
        if type(self.nominal_hz) is not int or self.nominal_hz not in (50, 60):
            raise ValueError("Use 50 or 60 Hz")
        if self.pmu_class not in ("P", "M"):
            raise ValueError("Use class P or M")

    @property
    def span_hz(self) -> int:
        return 2 if self.pmu_class == "P" else 5

    @property
    def exclusion_frames(self) -> int:
        return 2 if self.pmu_class == "P" else 7

    def limits(self, ramp: bool) -> tuple[float, float]:
        """Return FE in mHz and RFE in Hz/s for the signal-frequency test only."""
        rfe = 0.4 if self.pmu_class == "P" else (0.2 if ramp else 0.1)
        return (10.0 if ramp else 5.0), rfe


def error_screen(
    estimates: np.ndarray[Any, Any],
    reference: np.ndarray[Any, Any],
    *,
    limit: float,
    scale: float = 1.0,
) -> dict[str, Any]:
    """Score the complete scheduled grid. Gaps retain their denominator."""
    y = np.asarray(estimates, dtype=float)
    truth = np.asarray(reference, dtype=float)
    if (
        y.ndim != 1
        or not y.size
        or y.shape != truth.shape
        or not np.isfinite(truth).all()
    ):
        raise ValueError("Expected matching nonempty vectors and finite references")
    if not all(math.isfinite(x) and x > 0 for x in (scale, limit)):
        raise ValueError("Positive finite limit and unit conversion required")
    valid = np.isfinite(y)
    errors = (y[valid] - truth[valid]) * scale
    peak = float(np.max(np.abs(errors))) if errors.size else None
    # Only absorb floating-point roundoff in a subtraction near nominal frequency.
    violations = int(np.count_nonzero(np.abs(errors) > limit + 1e-10))
    if peak is None:
        status = "unavailable"
    elif violations:
        status = "exceeds_limit"
    elif not valid.all():
        status = "incomplete"
    else:
        status = "within_limit"
    return dict(
        expected=int(y.size),
        valid=int(valid.sum()),
        limit=limit,
        peak=peak,
        violations=violations,
        status=status,
        bias=float(np.mean(errors)) if errors.size else None,
        rms=float(np.sqrt(np.mean(errors**2))) if errors.size else None,
    )
