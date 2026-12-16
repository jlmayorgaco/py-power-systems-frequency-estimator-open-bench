"""
estimators/monophasic/f5_parametric/prony.py

PronyEstimator — Prony's method for parametric signal decomposition.

Algorithm sketch
─────────────────
  Fits the signal to a sum of damped sinusoids:
    x[n] ≈ Σ_k A_k · e^{(sigma_k + jω_k)·n·Ts}
  Solves a linear prediction equation for the poles, then extracts
  the dominant real-frequency component.

References
──────────
  Marple, S.L. (1987). Digital Spectral Analysis. Prentice-Hall.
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
from openfreqbench.estimators.monophasic.f5_parametric._modes import ModeEstimator


class PronyEstimator(ModeEstimator):
    """Prony's method parametric frequency estimator."""

    SPEC = EstimatorSpec(
        name="Prony",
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
        return {"fs": 10_000.0, "window_size": 512, "hop_size": 32, "model_order": 4}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[256, 512, 1024],
                    description="Analysis window length.",
                ),
                TuningParam(
                    name="model_order",
                    default=4,
                    type="int",
                    values=[2, 4, 6, 8, 10],
                    description="Number of complex exponential modes.",
                ),
            ],
            objective="RMSE_HZ",
        )

    def _configure(self) -> int:
        length = super()._configure()
        order = self._integer("model_order", 2, 10)
        self._columns = order + 1
        self._lag = max(1, min(int(self._fs / 500), length // (2 * order)))
        return length

    def _estimate(self, frame: NDArray[np.float64]) -> float:
        snapshots = self._snapshots(frame)
        # Newest predictor first, so [1, -a1, ..., -ap] is the pole polynomial.
        # Truncate weak singular directions to avoid resolving one slowly
        # varying tone into several nearly coincident poles.
        coefficients, _, rank, _ = np.linalg.lstsq(
            snapshots[:, -2::-1],
            snapshots[:, -1],
            rcond=1e-2,
        )
        if rank < 2:
            return float("nan")
        poles = np.roots(np.r_[1.0, -coefficients])
        hz = np.angle(poles) * (self._fs / (2 * np.pi * self._lag))
        return self._dominant(frame, np.asarray(hz, dtype=float))
