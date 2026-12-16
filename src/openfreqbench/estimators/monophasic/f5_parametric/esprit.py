"""
estimators/monophasic/f5_parametric/esprit.py

ESPRITEstimator — Estimation of Signal Parameters via Rotational Invariance Techniques.

Algorithm sketch
─────────────────
  Exploits the rotational invariance property of two overlapping
  signal subspaces to directly solve for the signal pole locations
  (frequencies) without a spectral scan.

References
──────────
  Roy, R. & Kailath, T. (1989). "ESPRIT — Estimation of signal
  parameters via rotational invariance techniques." IEEE Trans. ASSP,
  37(7), 984-995.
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


class ESPRITEstimator(SubspaceEstimator):
    """ESPRIT rotational-invariance subspace estimator."""

    SPEC = EstimatorSpec(
        name="ESPRIT",
        family="Parametric",
        family_path="monophasic/f5_parametric",
        complexity="O(N·M² + M³)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "window_size": 512, "hop_size": 32, "model_order": 2}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[256, 512, 1024],
                    description="Signal snapshot window length.",
                ),
                TuningParam(
                    name="model_order",
                    default=2,
                    type="int",
                    values=[2, 3, 4],
                    description="Number of complex poles to extract.",
                ),
            ],
            objective="RMSE_HZ",
        )

    def _configure(self) -> int:
        length = super()._configure()
        self._rank = self._integer("model_order", 2, 8)
        return length

    def _estimate(self, frame: NDArray[np.float64]) -> float:
        basis = self._subspace(frame, self._rank)
        if basis.shape[1] < 2:
            return float("nan")
        rotation, _, rank, _ = np.linalg.lstsq(basis[:-1], basis[1:], rcond=1e-9)
        if rank < basis.shape[1]:
            return float("nan")
        poles = np.linalg.eigvals(rotation)
        hz = np.angle(poles) * (self._fs / (2 * np.pi * self._lag))
        return self._dominant(frame, np.asarray(hz, dtype=np.float64))
