"""Causal positive-sequence front end shared by single-phase estimators.

``clarke-dsc4-v1`` applies the amplitude-invariant Clarke transform and a
quarter-cycle delayed signal cancellation::

    s[k]  = alpha[k] + j beta[k]
    s+[k] = (s[k] + j s[k - D]) / 2,   D = fs / (4 f_nominal)

For a positive sequence at ``f`` the response is
``cos(x) exp(-j x)`` with ``x = 2 pi (f - f_nominal) D / (2 fs)``, a group
delay of ``D / 2`` samples. A negative sequence leaves ``|sin(x)|``, zero only
at the nominal frequency. The front end does not track frequency.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Any

import numpy as np
from numpy.typing import NDArray

FRONT_END_ID = "clarke-dsc4-v1"
_SQRT3 = math.sqrt(3.0)


@dataclass(frozen=True)
class SequenceSample:
    """Front-end output at the time of the newest input sample.

    ``positive`` is the complex positive-sequence voltage in the input units
    (peak, if the inputs are peak). Its real part is the positive-sequence
    voltage of phase a. ``valid`` is false until the delay line is full and
    while a sample in use is not finite.
    """

    positive: complex
    valid: bool


def clarke(
    abc: NDArray[np.float64],
    order: str = "abc",
) -> NDArray[np.complex128]:
    """Return ``alpha + j beta`` of an ``(N, 3)`` record, amplitude invariant.

    ``order`` names the wiring. ``"acb"`` exchanges the last two channels first.
    """
    x = np.asarray(abc, dtype=float)
    if x.ndim != 2 or x.shape[1] != 3:
        raise ValueError(f"Expected shape (N, 3), got {x.shape}")
    a, b, c = (x[:, i] for i in _channels(order))
    return np.asarray((2 * a - b - c) / 3 + 1j * (b - c) / _SQRT3)


def _channels(order: str) -> tuple[int, int, int]:
    if order == "abc":
        return 0, 1, 2
    if order == "acb":
        return 0, 2, 1
    raise ValueError(f"Unknown phase order {order!r}")


def _taps(delay: float) -> tuple[int, tuple[float, ...]]:
    """Return the first offset and weights that delay a signal by ``delay``."""
    whole = math.floor(delay)
    x = delay - whole
    if x == 0:
        return whole, (1.0,)
    return whole - 1, (
        -x * (x - 1) * (x - 2) / 6,
        (x + 1) * (x - 1) * (x - 2) / 2,
        -(x + 1) * x * (x - 2) / 2,
        (x + 1) * x * (x - 1) / 6,
    )


class PositiveSequenceFrontEnd:
    """Streaming front end. ``update`` and ``run`` give the same output.

    Parameters
    ----------
    fs_hz, nominal_hz : float
        Sampling rate and the fixed frequency at which the negative sequence
        cancels. The quarter cycle must span at least two samples.
    order : str
        Declared wiring, ``"abc"`` or ``"acb"``. A wrong declaration selects
        the negative sequence.
    """

    def __init__(self, fs_hz: float, nominal_hz: float, order: str = "abc") -> None:
        if not (math.isfinite(fs_hz) and math.isfinite(nominal_hz)):
            raise ValueError("fs_hz and nominal_hz must be finite")
        if nominal_hz <= 0 or fs_hz < 8 * nominal_hz:
            raise ValueError("A quarter cycle must span at least two samples")
        _channels(order)
        self.fs_hz = float(fs_hz)
        self.nominal_hz = float(nominal_hz)
        self.order = order
        self.delay_samples = self.fs_hz / (4 * self.nominal_hz)
        self._first, self._weights = _taps(self.delay_samples)
        self.memory_samples = self._first + len(self._weights) - 1
        self.reset()

    @property
    def group_delay_s(self) -> float:
        """Delay of the positive-sequence phase. Outputs are not advanced."""
        return self.delay_samples / (2 * self.fs_hz)

    def describe(self) -> dict[str, Any]:
        """Return the identity, delay, memory and arithmetic per sample."""
        n = len(self._weights)
        return {
            "id": FRONT_END_ID,
            "nominal_hz": self.nominal_hz,
            "delay_samples": self.delay_samples,
            "group_delay_ms": 1e3 * self.group_delay_s,
            "memory_samples": self.memory_samples,
            "state_scalars": 2 * self.memory_samples,
            # Clarke: 1 doubling, 3 sums, 2 scalings. Delay: n products and
            # n - 1 sums per axis. Combination: 2 sums and 2 halvings.
            "multiplications": 3 + (2 * n if n > 1 else 0) + 2,
            "additions": 3 + 2 * (n - 1) + 2,
        }

    def reset(self) -> None:
        """Clear the delay line."""
        self._line: deque[complex] = deque(
            [0j] * (self.memory_samples + 1),
            maxlen=self.memory_samples + 1,
        )
        self._count = 0

    def update(self, a: float, b: float, c: float) -> SequenceSample:
        """Process one simultaneous sample of the three channels."""
        x = (float(a), float(b), float(c))
        a, b, c = (x[i] for i in _channels(self.order))
        self._line.appendleft(complex((2 * a - b - c) / 3, (b - c) / _SQRT3))
        self._count += 1
        re = im = 0.0
        for i, w in enumerate(self._weights):
            old = self._line[self._first + i]
            re += w * old.real
            im += w * old.imag
        new = self._line[0]
        out = complex((new.real - im) / 2, (new.imag + re) / 2)
        full = self._count > self.memory_samples
        finite = math.isfinite(out.real) and math.isfinite(out.imag)
        return SequenceSample(out, full and finite)

    def run(
        self,
        abc: NDArray[np.float64],
    ) -> tuple[NDArray[np.complex128], NDArray[np.bool_]]:
        """Process an ``(N, 3)`` record from a cleared state."""
        s = clarke(abc, self.order)
        n = len(s)
        re, im = np.zeros(n), np.zeros(n)
        for i, w in enumerate(self._weights):
            lag = self._first + i
            if lag < n:
                re[lag:] += w * s.real[: n - lag]
                im[lag:] += w * s.imag[: n - lag]
        out = np.empty(n, dtype=complex)
        out.real = (s.real - im) / 2
        out.imag = (s.imag + re) / 2
        valid = (np.arange(n) >= self.memory_samples) & np.isfinite(out)
        return out, np.asarray(valid)
