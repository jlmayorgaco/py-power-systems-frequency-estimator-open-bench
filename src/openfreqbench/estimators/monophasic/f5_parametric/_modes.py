"""Delayed snapshots for voltage samples with many observations per grid cycle."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.monophasic._causal_window import CausalWindowEstimator


class ModeEstimator(CausalWindowEstimator):
    """Use spaced lags for conditioning and check candidate modes at full rate."""

    _columns: int
    _lag: int

    def _configure(self) -> int:
        length = self._integer("window_size", 32, 65_536)
        self._phase = 2 * np.pi * np.arange(length) / self._fs
        return length

    def _snapshots(self, frame: NDArray[np.float64]) -> NDArray[np.float64]:
        # Keep every possible snapshot start, including the last one.
        width = (self._columns - 1) * self._lag + 1
        snapshots = np.lib.stride_tricks.sliding_window_view(frame, width)
        return np.ascontiguousarray(snapshots[:, :: self._lag])

    def _dominant(
        self,
        frame: NDArray[np.float64],
        frequencies: NDArray[np.float64],
    ) -> float:
        # A high-frequency tone can have the same angle at the chosen lag.
        # Require supporting energy on the original sampling grid.
        best = math.nan
        power = 0.05 * len(frame) * float(frame @ frame)
        for hz in frequencies:
            if self.MIN_VALID_FREQ_HZ - 1e-9 <= hz <= self.MAX_VALID_FREQ_HZ + 1e-9:
                projected = abs(np.exp(1j * hz * self._phase) @ frame) ** 2
                if projected > power:
                    power = projected
                    best = float(
                        np.clip(hz, self.MIN_VALID_FREQ_HZ, self.MAX_VALID_FREQ_HZ),
                    )
        return best


class SubspaceEstimator(ModeEstimator):
    """Extract the numerical signal subspace of a real lag covariance matrix."""

    def _configure(self) -> int:
        length = super()._configure()
        self._columns = 16
        self._lag = max(1, min(int(self._fs / 1_000), length // (2 * self._columns)))
        return length

    def _subspace(self, frame: NDArray[np.float64], rank: int) -> NDArray[np.float64]:
        snapshots = self._snapshots(frame)
        values, vectors = np.linalg.eigh(snapshots.T @ snapshots)
        # Omit singular directions below 1% in amplitude (squared in the
        # covariance). A single tone needs two even if more were requested.
        keep = values[-rank:] > 1e-4 * values[-1]
        return vectors[:, -rank:][:, keep]
