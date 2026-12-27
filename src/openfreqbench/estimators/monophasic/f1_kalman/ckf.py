"""
estimators/monophasic/f1_kalman/ckf.py  [CANONICAL]

CKFEstimator — Cubature Kalman Filter.

State model
───────────
  State vector:  x = [φ, ω]   (phase rad, angular frequency rad/s)
  Process model: φ[n] = φ[n-1] + ω[n-1]·Ts
                 ω[n] = ω[n-1]             (constant-frequency model)
  Measurement:   z[n] = A·sin(φ[n]) + noise   where A is amplitude estimate

Cubature Transform
────────────────────
  For state dimension L=2, the 3rd-degree spherical-radial cubature rule uses
  2L = 4 sigma points:
    ξ_i = sqrt(L) * e_i,   ξ_{i+L} = -sqrt(L) * e_i   for i=1..L
  where e_i are unit vectors.

  The sigma points are: X_i = x̂ + sqrt(P) * ξ_i,   X_{i+L} = x̂ - sqrt(P) * ξ_i
  where sqrt(P) is the Cholesky factor of the covariance matrix P.

  All sigma points have equal weight: W_i = 1/(2L) for i=1..2L.

References
──────────
  Arasaratnam, I. & Haykin, S. (2009). "Cubature Kalman Filters."
    IEEE Trans. Automatic Control, 54(6), 1254-1269.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.estimators.monophasic.f1_kalman._sigma import sigma_update
from openfreqbench.estimators.monophasic.f1_kalman._start import start_options


class CKFEstimator(BaseEstimator):
    """
    Cubature Kalman Filter (CKF) frequency estimator.

    Uses the cubature rule to handle the nonlinear measurement model.
    For the 2-state [φ, ω] model, CKF has the same accuracy as UKF but
    uses fewer sigma points (4 vs 5).

    Opt-in start options: ``nominal_hz``, ``initial_hz``, ``floor_policy`` and
    ``amplitude_policy``. See ``_start.py``.
    """

    SPEC = EstimatorSpec(
        name="CKF",
        family="Kalman",
        family_path="monophasic/f1_kalman",
        complexity="O(1)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "q_omega": 1.0, "r": 0.01}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="q_omega",
                    default=1.0,
                    type="float",
                    range=(1e-4, 10.0, 8),
                    description=(
                        "Process noise std-dev on angular frequency (rad/s/sample). "
                        "Larger → faster adaptation to frequency changes but noisier output."
                    ),
                ),
                TuningParam(
                    name="r",
                    default=0.01,
                    type="float",
                    range=(1e-4, 1.0, 8),
                    description="Measurement noise variance (V²).",
                ),
            ],
            objective="RMSE_HZ",
        )

    def reset(self) -> None:
        fs = float(self._config.get("fs", 10_000.0))
        self._fs = fs
        self._Ts = 1.0 / fs
        self._start = start_options(self._config, type(self))
        self._q_w = float(self._config.get("q_omega", 1.0))
        self._r = float(self._config.get("r", 0.01))

        # State: [phi, omega]
        self._x = np.array([0.0, 2.0 * math.pi * self._start.initial_hz], dtype=float)

        # Covariance (2x2)
        self._P = np.eye(2) * 10.0

        # Amplitude estimate (exponential moving average of |v|·√2)
        self._A = 1.0
        self._alpha_amp = 0.01  # smoothing coefficient

        # CKF parameters
        self._L = 2  # state dimension
        # Cubature parameter: sqrt(L) for scaling
        self._sqrt_L = math.sqrt(self._L)
        self._weights = np.full(4, 0.25)

        self._f_est = self._start.initial_hz
        self._n_samples: int = 0

    def structural_latency_samples(self) -> int:
        return int(2 * self._fs / self._start.nominal_hz)  # ≈ 2 fundamental cycles

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        self._n_samples += 1
        try:
            f = self._ckf_step(float(voltage))
        except Exception:
            return EstimatorOutput(frequency_hz=float("nan"), valid=False)

        valid = (
            math.isfinite(f)
            and self._n_samples > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= f <= self.MAX_VALID_FREQ_HZ
        )
        return EstimatorOutput(
            frequency_hz=f,
            valid=valid,
            phase_rad=float(self._x[0]),
            amplitude_pu=self._A,
        )

    # ── Internal CKF algorithm ─────────────────────────────────────────────────

    def _ckf_step(self, v: float) -> float:
        cycle = self._start.cycle
        if cycle is not None:
            peak = cycle.before(v)
            if peak is None:
                return self._f_est
            self._A = peak

        Ts = self._Ts
        q_w = self._q_w
        r = self._r
        A = self._A

        # ---- 1. Generate cubature sigma points ----
        # Compute Cholesky decomposition of covariance: P = S S^T
        try:
            S = np.linalg.cholesky(self._P)
        except np.linalg.LinAlgError:
            # If covariance is not positive-definite, add small regularization
            S = np.linalg.cholesky(self._P + np.eye(self._L) * 1e-6)

        # Cubature points: 2L points
        # Xi = [sqrt(L)*e1, -sqrt(L)*e1, sqrt(L)*e2, -sqrt(L)*e2] for L=2
        offsets = self._sqrt_L * S.T
        points = np.empty((4, 2))
        points[:2] = self._x + offsets
        points[2:] = self._x - offsets
        self._x, self._P = sigma_update(
            points,
            self._weights,
            self._weights,
            Ts,
            A,
            q_w,
            r,
            v,
        )

        # ---- 5. Enforce constraints ----
        # Wrap phase to [0, 2π)
        self._x[0] = self._x[0] % (2.0 * math.pi)

        # Keep angular frequency in physical range
        omega_lo = 2.0 * math.pi * self._start.floor_hz
        omega_hi = 2.0 * math.pi * (self.MAX_VALID_FREQ_HZ * 2.0)
        self._x[1] = max(omega_lo, min(omega_hi, self._x[1]))

        # Update amplitude estimate
        if cycle is None:
            self._A += self._alpha_amp * (abs(v) * math.sqrt(2.0) - self._A)
            self._A = max(1e-3, self._A)

        self._f_est = self._x[1] / (2.0 * math.pi)
        return self._f_est

    # Backward-compat
    def _step(self, v_sample: float) -> float:
        return self._ckf_step(float(v_sample))
