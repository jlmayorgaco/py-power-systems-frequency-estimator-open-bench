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

  Since L+λ = α²(L+κ), it must be positive: it divides every weight and scales P
  before its Cholesky factorisation. Zero divides by zero and a negative value
  has no real square root, so alpha = 0 and κ <= -L = -2 raise ValueError.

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
from openfreqbench.estimators.monophasic.f1_kalman._sigma import sigma_update
from openfreqbench.estimators.monophasic.f1_kalman._start import start_options


class UKFEstimator(BaseEstimator):
    """
    Unscented Kalman Filter (UKF) frequency estimator.

    Uses the unscented transform to handle the nonlinear measurement
    model without linearization. More accurate than EKF for highly
    nonlinear systems, with similar computational complexity.

    Opt-in start options: ``nominal_hz``, ``initial_hz``, ``floor_policy`` and
    ``amplitude_policy``. See ``_start.py``.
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
                    values=[-1.0, 0.0, 1.0, 2.0],
                    description="UKF secondary scaling parameter κ (> -L = -2). Usually set to 0 or 3-L.",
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
        self._alpha = float(self._config.get("alpha", 1e-3))
        self._beta = float(self._config.get("beta", 2.0))
        self._kappa = float(self._config.get("kappa", 0.0))

        # State: [phi, omega]
        self._x = np.array([0.0, 2.0 * math.pi * self._start.initial_hz], dtype=float)

        # Covariance (2x2)
        self._P = np.eye(2) * 10.0

        # Amplitude estimate (exponential moving average of |v|·√2)
        self._A = 1.0
        self._alpha_amp = 0.01  # smoothing coefficient

        # UKF parameters
        self._L = 2  # state dimension
        self._lambda = self._alpha**2 * (self._L + self._kappa) - self._L
        # Test the computed sum: a tiny alpha can also round it to zero.
        if self._L + self._lambda <= 0:
            raise ValueError(
                "UKF needs L + lambda = alpha**2 * (L + kappa) > 0 with L = 2; "
                f"got alpha={self._alpha!r}, kappa={self._kappa!r}",
            )

        # Weights for sigma points
        self._Wm = np.full(2 * self._L + 1, 1.0 / (2 * (self._L + self._lambda)))
        self._Wc = np.full(2 * self._L + 1, 1.0 / (2 * (self._L + self._lambda)))
        self._Wm[0] = self._lambda / (self._L + self._lambda)
        self._Wc[0] = self._Wm[0] + (1 - self._alpha**2 + self._beta)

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

    def _sigma_points(self) -> np.ndarray[Any, Any]:
        # P = L @ L.T. Each offset must be a COLUMN of the lower factor.
        offsets = np.linalg.cholesky((self._L + self._lambda) * self._P).T
        points = np.empty((5, 2))
        points[0] = self._x
        points[1:3] = self._x + offsets
        points[3:] = self._x - offsets
        return points

    def _ukf_step(self, v: float) -> float:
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

        self._x, self._P = sigma_update(
            self._sigma_points(),
            self._Wm,
            self._Wc,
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
        return self._ukf_step(float(v_sample))
