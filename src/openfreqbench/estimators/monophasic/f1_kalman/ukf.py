"""
estimators/monophasic/f1_kalman/ukf.py  [CANONICAL]

UKFEstimator — Unscented Kalman Filter for frequency estimation.

State model
───────────
  State vector:  x = [φ, ω]   (phase rad, angular frequency rad/s)
  Process model: φ[n] = φ[n-1] + ω[n-1]·Ts
                 ω[n] = ω[n-1]             (constant-frequency model)
  Measurement:   z[n] = A·sin(φ[n]) + noise   where A is amplitude estimate

Unscented Transform
───────────────────
  For state dimension L=2, generate 2L+1=5 sigma points:
    X[0] = x̂
    X[i] = x̂ + (√((L+λ)P))_i       for i=1..L
    X[i] = x̂ - (√((L+λ)P))_(i-L)   for i=L+1..2L
  where λ = α²(L+κ) - L, and alpha, β, κ are UKF parameters.

  Weights for mean:  W₀^(m) = λ/(L+λ),  Wᵢ^(m) = 1/(2(L+λ))
  Weights for covariance: W₀^(c) = λ/(L+λ) + (1-α²+β),  Wᵢ^(c) = 1/(2(L+λ))

References
──────────
  Julier, S.J. & Uhlmann, J.K. (1997). "A new extension of the Kalman filter to
    nonlinear systems." Proceedings of AeroSense: 11th International Symposium on
    Aerospace/Defense Sensing, Simulation and Controls, Multi Sensor Fusion,
    Tracking and Resource Management II, 3068, pp. 182-193.

  Wan, E.A. & van der Merwe, R. (2000). "The unscented Kalman filter for
    nonlinear estimation." In Adaptive Systems for Signal Processing,
    Communications, and Control Symposium (AS-SPCC), Alberta, Canada, 2000.

  Julier, S. & Uhlmann, J. (2004). "Unscented filtering and nonlinear
    estimation." Proceedings of the IEEE, 92(3), 401-422.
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


class UKFEstimator(BaseEstimator):
    """
    Unscented Kalman Filter (UKF) frequency estimator.

    Uses the unscented transform to handle the nonlinear measurement
    model without linearization. More accurate than EKF for highly
    nonlinear systems, with similar computational complexity.
    """

    SPEC = EstimatorSpec(
        name="UKF",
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
        return {
            "fs": 10_000.0,
            "q_omega": 1.0,
            "r": 0.01,
            "alpha": 1e-3,
            "beta": 2.0,
            "kappa": 0.0,
        }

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
                        "Process noise for angular frequency state. "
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
                TuningParam(
                    name="alpha",
                    default=1e-3,
                    type="float",
                    values=[1e-4, 1e-3, 1e-2, 0.1, 1.0],
                    description="UKF spread parameter alpha. Controls spread of sigma points.",
                ),
                TuningParam(
                    name="beta",
                    default=2.0,
                    type="float",
                    values=[1.0, 2.0, 3.0, 4.0, 5.0],
                    description="UKF parameter β. Incorporates prior knowledge of distribution (2.0 optimal for Gaussian).",
                ),
                TuningParam(
                    name="kappa",
                    default=0.0,
                    type="float",
                    values=[-2.0, -1.0, 0.0, 1.0, 2.0],
                    description="UKF secondary scaling parameter κ. Usually set to 0 or 3-L.",
                ),
            ],
            objective="RMSE_HZ",
        )

    def reset(self) -> None:
        fs = float(self._config.get("fs", 10_000.0))
        self._fs = fs
        self._Ts = 1.0 / fs
        self._q_w = float(self._config.get("q_omega", 1.0))
        self._r = float(self._config.get("r", 0.01))
        self._alpha = float(self._config.get("alpha", 1e-3))
        self._beta = float(self._config.get("beta", 2.0))
        self._kappa = float(self._config.get("kappa", 0.0))

        # State: [phi, omega]
        self._x = np.array([0.0, 2.0 * math.pi * self.NOMINAL_FREQ_HZ], dtype=float)

        # Covariance (2x2)
        self._P = np.eye(2) * 10.0

        # Amplitude estimate (exponential moving average of |v|·√2)
        self._A = 1.0
        self._alpha_amp = 0.01  # smoothing coefficient

        # UKF parameters
        self._L = 2  # state dimension
        self._lambda = self._alpha**2 * (self._L + self._kappa) - self._L

        # Weights for sigma points
        self._Wm = np.full(2 * self._L + 1, 1.0 / (2 * (self._L + self._lambda)))
        self._Wc = np.full(2 * self._L + 1, 1.0 / (2 * (self._L + self._lambda)))
        self._Wm[0] = self._lambda / (self._L + self._lambda)
        self._Wc[0] = self._Wm[0] + (1 - self._alpha**2 + self._beta)

        self._f_est = self.NOMINAL_FREQ_HZ
        self._n_samples: int = 0

    def structural_latency_samples(self) -> int:
        return int(2 * self._fs / self.NOMINAL_FREQ_HZ)  # ≈ 2 fundamental cycles

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        self._n_samples += 1
        try:
            f = self._ukf_step(float(voltage))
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

    # ── Internal UKF algorithm ─────────────────────────────────────────────────

    def _ukf_step(self, v: float) -> float:
        Ts = self._Ts
        q_w = self._q_w
        r = self._r
        A = self._A

        # ---- 1. Generate sigma points ----
        # Square root of (L+lambda) * P
        sqrt_P = np.linalg.cholesky((self._L + self._lambda) * self._P)

        # Sigma points matrix (2L+1 x L)
        X = np.zeros((2 * self._L + 1, self._L))
        X[0] = self._x
        for i in range(self._L):
            X[i + 1] = self._x + sqrt_P[i]
            X[i + 1 + self._L] = self._x - sqrt_P[i]

        # ---- 2. Predict sigma points ----
        X_pred = np.zeros_like(X)
        for i in range(2 * self._L + 1):
            phi, omega = X[i]
            # Process model: phi += omega * Ts, omega unchanged
            X_pred[i, 0] = phi + omega * Ts
            X_pred[i, 1] = omega

        # Predicted state mean
        x_pred = self._Wm @ X_pred

        # Predicted state covariance
        P_pred = np.zeros((self._L, self._L))
        for i in range(2 * self._L + 1):
            diff = X_pred[i] - x_pred
            P_pred += self._Wc[i] * np.outer(diff, diff)
        # Add process noise
        Q = np.array([[0.0, 0.0], [0.0, q_w**2]])
        P_pred += Q

        # ---- 3. Transform sigma points through measurement function ----
        Z_pred = np.zeros(2 * self._L + 1)
        for i in range(2 * self._L + 1):
            phi = X_pred[i, 0]
            Z_pred[i] = A * math.sin(phi)  # h(x) = A*sin(phi)

        # Predicted measurement mean
        z_pred = self._Wm @ Z_pred

        # Predicted measurement covariance
        P_zz = 0.0
        for i in range(2 * self._L + 1):
            diff = Z_pred[i] - z_pred
            P_zz += self._Wc[i] * diff * diff
        P_zz += r  # measurement noise

        # Cross-covariance
        P_xz = np.zeros(self._L)
        for i in range(2 * self._L + 1):
            diff_x = X_pred[i] - x_pred
            diff_z = Z_pred[i] - z_pred
            P_xz += self._Wc[i] * diff_x * diff_z

        # ---- 4. Kalman update ----
        K = P_xz / P_zz  # Kalman gain (L x 1)
        self._x = x_pred + K * (v - z_pred)
        self._P = P_pred - np.outer(K, K) * P_zz

        # ---- 5. Enforce constraints ----
        # Wrap phase to [0, 2π)
        self._x[0] = self._x[0] % (2.0 * math.pi)

        # Keep angular frequency in physical range
        omega_lo = 2.0 * math.pi * (self.MIN_VALID_FREQ_HZ * 0.5)
        omega_hi = 2.0 * math.pi * (self.MAX_VALID_FREQ_HZ * 2.0)
        self._x[1] = max(omega_lo, min(omega_hi, self._x[1]))

        # Update amplitude estimate
        self._A += self._alpha_amp * (abs(v) * math.sqrt(2.0) - self._A)
        self._A = max(1e-3, self._A)

        self._f_est = self._x[1] / (2.0 * math.pi)
        return self._f_est

    # Backward-compat
    def _step(self, v_sample: float) -> float:
        return self._ukf_step(float(v_sample))
