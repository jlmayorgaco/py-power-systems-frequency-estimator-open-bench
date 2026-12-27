"""Opt-in nominal frequency, frequency floor and amplitude start of #341.

Configuration keys read by UKF, CKF, EKF_Freq, Adaptive_EKF and RAEKF. They are
absent from ``default_config()`` and leaving them out keeps the published outputs.

``nominal_hz``
    Default 60. Sets the two-cycle startup mask, the RMS window and the scaled floor.
``initial_hz``
    Initial internal frequency. Default ``nominal_hz``.
``floor_policy``
    "legacy-v1" (default) clips the internal frequency at 20 Hz.
    "nominal-scaled-v1" clips it at half of ``nominal_hz``.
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
from typing import Any

from openfreqbench.estimators.common.types import EstimatorSpec

LEGACY = "legacy-v1"
SCALED_FLOOR = "nominal-scaled-v1"
RMS_START = "rms-start-v1"
FLOOR_RATIO = 0.5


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


class StartOptions:
    """Validated start options of one filter, with a fresh amplitude window."""

    def __init__(self, config: dict[str, Any], spec: EstimatorSpec) -> None:
        low, high = spec.min_valid_freq_hz, spec.max_valid_freq_hz
        self.nominal_hz = float(config.get("nominal_hz", spec.nominal_freq_hz))
        self.initial_hz = float(config.get("initial_hz", self.nominal_hz))
        for name in ("nominal_hz", "initial_hz"):
            if not low <= getattr(self, name) <= high:
                raise ValueError(
                    f"{spec.name} needs {name} between {low} and {high} Hz",
                )
        floor = config.get("floor_policy", LEGACY)
        if floor not in (LEGACY, SCALED_FLOOR):
            raise ValueError(f"Unknown {spec.name} floor_policy: {floor!r}")
        self.floor_hz = low * 0.5 if floor == LEGACY else FLOOR_RATIO * self.nominal_hz
        amplitude = config.get("amplitude_policy", LEGACY)
        if amplitude not in (LEGACY, RMS_START):
            raise ValueError(f"Unknown {spec.name} amplitude_policy: {amplitude!r}")
        self.cycle: CycleRMS | None = None
        if amplitude == RMS_START:
            fs = float(config.get("fs", 10_000.0))
            self.cycle = CycleRMS(round(fs / self.nominal_hz))
