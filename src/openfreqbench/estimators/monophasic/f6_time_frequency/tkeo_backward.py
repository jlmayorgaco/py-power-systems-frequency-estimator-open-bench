"""Streaming backward-difference Teager energy frequency estimator."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
from numpy.typing import NDArray

STARTUP = 0
FRESH = 1
ENERGY = 2
DOMAIN = 3
RANGE = 4

_SCALE = 2.0 * math.pi / 10_000.0


@dataclass(frozen=True)
class TKEOSnapshot:
    """Immutable state of a streaming estimator."""

    samples: int
    last_fresh: int | None
    counts: tuple[int, ...]
    hz: float
    history: tuple[float, ...]


class TKEOBackwardV1:
    """Backward-difference TKEO sampled at 10 kHz, initialized at 60 Hz.

    Each sample returns (filtered Hz, initialized, decision). Validity flags
    remain set after the first accepted observation, even during a long hold.
    Only FRESH marks an accepted candidate. The snapshot uses zero-based
    stream indices. Blocks are transactional and never restart the warmup.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._state = TKEOSnapshot(0, None, (0, 0, 0, 0, 0), 60.0, ())

    def snapshot(self) -> TKEOSnapshot:
        return self._state

    @staticmethod
    def _advance(state: TKEOSnapshot, x: float) -> tuple[TKEOSnapshot, int]:
        history = state.history
        hz = state.hz
        code = STARTUP
        if len(history) >= 3:
            a, b, c = history[-3:]
            px = c * c - b * x
            u, v, w = b - a, c - b, x - c
            py = v * v - u * w
            denominator = 2.0 * px
            if not all(map(math.isfinite, (px, u, v, w, py, denominator))):
                raise OverflowError("TKEO energy overflow")
            if abs(px) <= 1e-10 or py < 0.0:
                code = ENERGY
            else:
                arg = 1.0 - py / denominator
                if not math.isfinite(arg):
                    raise OverflowError("TKEO ratio overflow")
                if not -1.0 <= arg <= 1.0:
                    code = DOMAIN
                else:
                    raw = math.acos(arg) / _SCALE
                    if raw < 10.0 or raw > 120.0:
                        code = RANGE
                    else:
                        code = FRESH
                        hz = 0.99 * hz + 0.01 * raw
            if code != FRESH:
                hz = 0.99 * hz + 0.01 * hz
        counts = list(state.counts)
        counts[code] += 1
        next_state = TKEOSnapshot(
            state.samples + 1,
            state.samples if code == FRESH else state.last_fresh,
            tuple(counts),
            hz,
            (*history[-3:], x),
        )
        return next_state, code

    def update(self, voltage: float) -> tuple[float, bool, int]:
        if isinstance(voltage, bool | np.bool_) or not isinstance(
            voltage,
            int | float | np.integer | np.floating,
        ):
            raise ValueError("Voltage must be real")
        x = float(voltage)
        if not math.isfinite(x):
            raise ValueError("Voltage must be finite")
        state, code = self._advance(self._state, x)
        self._state = state
        return state.hz, state.last_fresh is not None, code

    def process_block(
        self,
        voltage: NDArray[np.floating] | NDArray[np.integer],
    ) -> tuple[NDArray[np.float64], NDArray[np.bool_], NDArray[np.uint8]]:
        if (
            not isinstance(voltage, np.ndarray)
            or np.ma.isMaskedArray(voltage)
            or voltage.ndim != 1
        ):
            raise ValueError("Voltage must be a one-dimensional array")
        if voltage.dtype.kind not in "fiu":
            raise ValueError("Voltage must contain real numbers")
        if not np.isfinite(voltage).all():
            raise ValueError("Voltage must be finite")
        hz = np.empty(len(voltage), dtype=np.float64)
        valid = np.empty(len(voltage), dtype=np.bool_)
        codes = np.empty(len(voltage), dtype=np.uint8)
        state = self._state
        for i, value in enumerate(voltage):
            x = float(value)
            if not math.isfinite(x):
                raise OverflowError("Voltage exceeds float64 range")
            state, code = self._advance(state, x)
            hz[i], valid[i], codes[i] = state.hz, state.last_fresh is not None, code
        self._state = state
        return hz, valid, codes
