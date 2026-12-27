"""Opt-in nominal frequency, frequency floor and amplitude start of #341.

Configuration keys read by UKF, CKF, EKF_Freq, Adaptive_EKF and RAEKF. They are
absent from ``default_config()`` and leaving them out keeps the published outputs.

``nominal_hz``
    Default 60. Sets the two-cycle startup mask, the RMS window and the scaled floor.
``initial_hz``
    Initial internal frequency. Default ``nominal_hz``.
``floor_policy``
    "legacy-v1" (default) clips the internal frequency at 20 Hz.
    "nominal-scaled-v1" clips it at half of ``nominal_hz``, up to 10 Hz below the
    validity band (30 Hz). A filter held at the limit would otherwise read as
    valid near a nominal of 80 Hz. The internal frequency cannot follow a tone
    below the limit.
``amplitude_policy``
    "legacy-v1" (default) keeps the amplitude rule of each filter.
    "rms-start-v1" stores the first nominal cycle without updating the state.
    It then uses the RMS peak of the previous cycle, at a cost that grows with
    the samples per cycle.

The evidence is synthetic. See docs/next/KALMAN341.md for gains and losses.
"""

from __future__ import annotations

from collections import deque
import math
from typing import Any, NamedTuple

from openfreqbench.estimators.common.base import BaseEstimator

LEGACY = "legacy-v1"
SCALED_FLOOR = "nominal-scaled-v1"
RMS_START = "rms-start-v1"
FLOOR_RATIO = 0.5
FLOOR_GAP_HZ = 10.0
MIN_CYCLE_SAMPLES = 4


class CycleRMS:
    """RMS peak of the previous nominal cycle."""

    def __init__(self, length: int) -> None:
        self._squares: deque[float] = deque(maxlen=length)
        self._length = length

    def before(self, v: float) -> float | None:
        """Peak of the samples before ``v``, or None until they fill one cycle."""
        peak = None
        if len(self._squares) == self._length:
            # NaN first, so that max() keeps it.
            peak = max(math.sqrt(2.0 * sum(self._squares) / self._length), 1e-3)
        self._squares.append(v * v)
        return peak


class StartOptions(NamedTuple):
    """Start options of one filter, with a fresh amplitude window."""

    nominal_hz: float
    initial_hz: float
    floor_hz: float
    cycle: CycleRMS | None


def start_options(config: dict[str, Any], cls: type[BaseEstimator]) -> StartOptions:
    """Read and validate the opt-in keys. Called by ``reset()``."""
    low, high = cls.MIN_VALID_FREQ_HZ, cls.MAX_VALID_FREQ_HZ
    nominal_hz = float(config.get("nominal_hz", cls.NOMINAL_FREQ_HZ))
    initial_hz = float(config.get("initial_hz", nominal_hz))
    for name, value in (("nominal_hz", nominal_hz), ("initial_hz", initial_hz)):
        if not low <= value <= high:
            raise ValueError(f"{cls.NAME} needs {name} between {low} and {high} Hz")
    floor = config.get("floor_policy", LEGACY)
    if floor not in (LEGACY, SCALED_FLOOR):
        raise ValueError(f"Unknown {cls.NAME} floor_policy: {floor!r}")
    floor_hz = low * 0.5
    if floor == SCALED_FLOOR:
        floor_hz = min(FLOOR_RATIO * nominal_hz, low - FLOOR_GAP_HZ)
    amplitude = config.get("amplitude_policy", LEGACY)
    if amplitude not in (LEGACY, RMS_START):
        raise ValueError(f"Unknown {cls.NAME} amplitude_policy: {amplitude!r}")
    cycle = None
    if amplitude == RMS_START:
        length = round(float(config.get("fs", 10_000.0)) / nominal_hz)
        if length < MIN_CYCLE_SAMPLES:
            raise ValueError(
                f"{cls.NAME} needs {MIN_CYCLE_SAMPLES} samples per nominal "
                f"cycle for {RMS_START}, got {length}",
            )
        cycle = CycleRMS(length)
    return StartOptions(nominal_hz, initial_hz, floor_hz, cycle)
