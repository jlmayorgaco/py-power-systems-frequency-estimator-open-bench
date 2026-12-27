"""
estimators/monophasic/f1_kalman/adaptive_ekf.py  [CANONICAL]

AdaptiveEKFEstimator — EKF with innovation-based gain adaptation (no Huber).

Algorithm
─────────
  State vector:  x = [φ, ω]   (phase rad, angular frequency rad/s)
  Process model: φ[n] = φ[n-1] + ω[n-1]·Ts
                 ω[n] = ω[n-1]             (constant-frequency model)
  Measurement:   z[n] = A·sin(φ[n]) + noise   where A is amplitude estimate

  The estimator uses a standard EKF predict-update cycle but adapts the
  measurement noise covariance R̂ based on the innovation sequence.
  Specifically, it maintains an exponential moving average of the squared
  innovation to estimate the current measurement noise power.

References
──────────
  Sage, A.P. & Melsa, J.L. (1971). Estimation Theory with Applications to
    Communications and Control. McGraw-Hill.  (Ch. 8 on adaptive filtering)
  Maybeck, P.S. (1982). Stochastic Models, Estimation, and Control, Volume 1.
    Academic Press.  (Sec. 6-2.3 on adaptive Kalman filtering)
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
from openfreqbench.estimators.monophasic.f1_kalman._start import start_options


class AdaptiveEKFEstimator(BaseEstimator):
    """
    Adaptive EKF with innovation-based measurement noise adaptation.

    Unlike the RAEKF which uses Huber weighting, this estimator adjusts
    the measurement noise covariance R̂ based on the innovation sequence
    using exponential forgetting.  It tracks the empirical innovation
    variance and uses it to scale the measurement noise in the Kalman gain.

    Opt-in start options: ``nominal_hz``, ``initial_hz``, ``floor_policy`` and
    ``amplitude_policy``. See ``_start.py``.
    """

    SPEC = EstimatorSpec(
        name="Adaptive_EKF",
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
            "window_size": 50,
            "forget_factor": 0.98,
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
                    description="Base measurement noise variance (V²).",
                ),
                TuningParam(
                    name="forget_factor",
                    default=0.98,
                    type="float",
                    values=[0.95, 0.97, 0.98, 0.99, 0.995],
                    description=(
                        "Exponential forgetting factor for innovation variance estimate. "
                        "Values closer to 1.0 → slower adaptation but smoother estimates."
                    ),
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
        self._r_base = float(self._config.get("r", 0.01))
        self._forget_factor = float(self._config.get("forget_factor", 0.98))

        # State: [phi, omega]
        self._x = np.array([0.0, 2.0 * math.pi * self._start.initial_hz], dtype=float)

        # Covariance (2x2)
        self._P = np.eye(2) * 10.0

        # Amplitude estimate (exponential moving average of |v|·√2)
        self._A = 1.0
        self._alpha_amp = 0.01  # smoothing coefficient

        # Adaptive measurement noise
        self._r_hat = self._r_base  # current estimate of measurement noise variance
        self._innov2_ema = (
            self._r_base
        )  # EMA of innovation squared (initialized to base R)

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
            f = self._adekf_step(float(voltage))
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

    # ── Internal Adaptive EKF algorithm ────────────────────────────────────────

    def _adekf_step(self, v: float) -> float:
        cycle = self._start.cycle
        if cycle is not None:
            peak = cycle.before(v)
            if peak is None:
                return self._f_est
            self._A = peak

        Ts = self._Ts
        q_w = self._q_w
        r_base = self._r_base
        forget_factor = self._forget_factor
        A = self._A

        phi, omega = self._x

        # ── Predict ───────────────────────────────────────────────────────────
        phi_pred = phi + omega * Ts
        omega_pred = omega

        F = np.array([[1.0, Ts], [0.0, 1.0]])
        Q = np.array([[0.0, 0.0], [0.0, q_w**2]])

        P_pred = F @ self._P @ F.T + Q
        # Joseph-form safety: symmetrize and clamp
        P_pred = 0.5 * (P_pred + P_pred.T)
        np.clip(P_pred, -1e8, 1e8, out=P_pred)

        # ── Update ────────────────────────────────────────────────────────────
        z_pred = A * math.sin(phi_pred)
        innov = v - z_pred

        H = np.array([[A * math.cos(phi_pred), 0.0]])

        # Measurement noise: use adaptive estimate
        r = self._r_hat

        S = float((H @ P_pred @ H.T).item()) + r
        K = (P_pred @ H.T) / S

        # State update
        self._x = np.array([phi_pred, omega_pred]) + K.ravel() * innov

        # Joseph-form covariance update
        IKH = np.eye(2) - K @ H
        self._P = IKH @ P_pred @ IKH.T + r * (K @ K.T)
        # Symmetrize for numerical stability
        self._P = 0.5 * (self._P + self._P.T)

        # Wrap phase to [0, 2π)
        self._x[0] = self._x[0] % (2.0 * math.pi)

        # Keep angular frequency in physical range
        omega_lo = 2.0 * math.pi * self._start.floor_hz
        omega_hi = 2.0 * math.pi * (self.MAX_VALID_FREQ_HZ * 2.0)
        self._x[1] = max(omega_lo, min(omega_hi, self._x[1]))

        # ── Amplitude and Adaptive Noise Updates ───────────────────────────────
        # Amplitude estimate (exponential moving average of |v|·√2)
        if cycle is None:
            self._A += self._alpha_amp * (abs(v) * math.sqrt(2.0) - self._A)
            self._A = max(1e-3, self._A)

        # Adaptive measurement noise: exponential moving average of innovation squared
        innov2 = innov * innov
        self._innov2_ema = (
            forget_factor * self._innov2_ema + (1.0 - forget_factor) * innov2
        )
        # Blend with base noise to prevent divergence
        self._r_hat = r_base + 0.1 * (self._innov2_ema - r_base)
        # Clamp to reasonable bounds
        self._r_hat = max(1e-6, min(self._r_hat, 10.0))

        self._f_est = self._x[1] / (2.0 * math.pi)
        return self._f_est

    # Backward-compat
    def _step(self, v_sample: float) -> float:
        return self._adekf_step(float(v_sample))
