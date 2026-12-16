"""
estimators/monophasic/f5_parametric/music.py

MUSICEstimator — Multiple Signal Classification (MUSIC) spectrum.

Algorithm sketch
─────────────────
  Eigen-decomposes the autocorrelation matrix R = E[x·xᴴ] of a signal
  snapshot.  Projects onto the noise subspace; frequency peaks of the
  MUSIC pseudo-spectrum correspond to signal components.

References
──────────
  Schmidt, R.O. (1986). "Multiple emitter location and signal parameter
  estimation." IEEE Trans. Antennas Propag., 34(3), 276-280.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.common.types import (
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.estimators.monophasic.f5_parametric._modes import SubspaceEstimator


class MUSICEstimator(SubspaceEstimator):
    """MUSIC subspace frequency estimator."""

    SPEC = EstimatorSpec(
        name="MUSIC",
        family="Parametric",
        family_path="monophasic/f5_parametric",
        complexity="O(N·M² + M³ + B·M·p)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {
            "fs": 10_000.0,
            "window_size": 512,
            "hop_size": 32,
            "model_order": 2,
            "n_freq_bins": 1024,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[256, 512, 1024],
                    description="Autocorrelation snapshot length.",
                ),
                TuningParam(
                    name="model_order",
                    default=2,
                    type="int",
                    values=[1, 2, 3, 4],
                    description="Expected number of sinusoidal components.",
                ),
                TuningParam(
                    name="n_freq_bins",
                    default=1024,
                    type="int",
                    values=[512, 1024, 2048],
                    description="MUSIC pseudo-spectrum frequency resolution.",
                ),
            ],
            objective="RMSE_HZ",
        )

    def _configure(self) -> int:
        length = super()._configure()
        self._rank = 2 * self._integer("model_order", 1, 4)
        bins = self._integer("n_freq_bins", 16, 16_384)
        self._step_hz = (self.MAX_VALID_FREQ_HZ - self.MIN_VALID_FREQ_HZ) / (bins - 1)
        # One guard bin on either side prevents accepting a clipped edge peak.
        self._grid = self.MIN_VALID_FREQ_HZ + np.arange(-1, bins + 1) * self._step_hz
        phase = 2 * np.pi * self._lag * np.arange(self._columns) / self._fs
        self._steering = np.exp(1j * np.outer(self._grid, phase))
        return length

    def _estimate(self, frame: NDArray[np.float64]) -> float:
        basis = self._subspace(frame, self._rank)
        if basis.shape[1] < 2:
            return float("nan")
        # Noise projection squared = ||a||² - ||U_signal^H a||².
        projected = self._steering @ basis
        noise = self._columns - np.sum(np.abs(projected) ** 2, axis=1)
        index = int(np.argmin(noise))
        if index == 0 or index == len(noise) - 1:
            return float("nan")
        left, middle, right = noise[index - 1 : index + 2]
        curvature = left + right - 2 * middle
        if curvature <= 1e-14:
            return float("nan")
        # A resolved grid pole already has zero noise energy up to roundoff.
        offset = 0.0 if middle < 1e-12 else 0.5 * (left - right) / curvature
        hz = self._grid[index] + offset * self._step_hz
        return self._dominant(frame, np.array([hz]))
