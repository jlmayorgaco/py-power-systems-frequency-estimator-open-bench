"""Frame timing and numerical guards for the classical single-phase estimators."""

from __future__ import annotations

from abc import abstractmethod
from collections import deque
import math
from numbers import Integral, Real

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.nominal import nominal_frequency
from openfreqbench.estimators.common.types import EstimatorOutput


class CausalWindowEstimator(BaseEstimator):
    """Publish one estimate per completed frame and hold its value and mask."""

    def _integer(self, name: str, low: int, high: int) -> int:
        value = self._config[name]
        if (
            isinstance(value, bool)
            or not isinstance(value, Integral)
            or not low <= int(value) <= high
        ):
            raise ValueError(f"{name} must be an integer in [{low}, {high}]")
        return int(value)

    @abstractmethod
    def _configure(self) -> int:
        """Prepare the solver and return the required number of input samples."""

    @abstractmethod
    def _estimate(self, frame: NDArray[np.float64]) -> float:
        """Return the frequency in Hz or NaN for an unresolved frame."""

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        fs = self._config["fs"]
        if (
            not isinstance(fs, Real)
            or not math.isfinite(fs)
            or fs <= 2 * self.MAX_VALID_FREQ_HZ
        ):
            raise ValueError(
                "fs must be finite and above twice the upper frequency limit",
            )
        self._fs = float(fs)
        self._length = self._configure()
        self._hop = self._integer("hop_size", 1, self._length)
        self._samples: deque[float] = deque(maxlen=self._length)
        self._clear()

    def _clear(self) -> None:
        self._samples.clear()
        self._remaining = self._length
        self._frequency = self.NOMINAL_FREQ_HZ
        self._valid = False

    def structural_latency_samples(self) -> int:
        """Return the first possible output index after reset, on a zero-based grid."""
        return self._length - 1

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        """Consume a sample on the configured regular grid. A gap restarts acquisition."""
        if (
            not isinstance(voltage, Real)
            or not isinstance(timestamp, Real)
            or not math.isfinite(voltage)
            or not math.isfinite(timestamp)
        ):
            self._clear()
        else:
            self._samples.append(float(voltage))
            self._remaining -= 1
            if self._remaining == 0:
                self._remaining = self._hop
                self._solve()
        return EstimatorOutput(frequency_hz=self._frequency, valid=self._valid)

    def _solve(self) -> None:
        frame = np.fromiter(self._samples, dtype=float, count=self._length)
        scale = float(np.max(np.abs(frame)))
        self._valid = False
        self._frequency = self.NOMINAL_FREQ_HZ
        if scale <= 1e-12:
            return
        frame /= scale
        if np.ptp(frame) <= 1e-12:
            return
        try:
            hz = self._estimate(frame)
        except np.linalg.LinAlgError:
            return
        if self.MIN_VALID_FREQ_HZ <= hz <= self.MAX_VALID_FREQ_HZ:
            self._valid = True
            self._frequency = float(hz)

    def _step(self, v_sample: float) -> float:
        return self.update(v_sample).frequency_hz
