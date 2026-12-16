"""
estimators/monophasic/f1_kalman/linear_kalman.py  [CANONICAL]

LinearKalmanEstimator — Linear Kalman Filter via DFT state-space model.

State model
───────────
  State vector:  x = [a_c, a_s, ω]   (cosine/sine phasor coefficients, angular frequency rad/s)
                 where the signal model is: v[n] = a_c·cos(φ[n]) + a_s·sin(φ[n])
                 and φ[n] = ω[n]·t[n] relative to the reset origin for stationary fits.

  Process model:
    a_c[n] = a_c[n-1]           (cosine coefficient - constant if amplitude stable)
    a_s[n] = a_s[n-1]           (sine coefficient - constant if amplitude stable)
    ω[n]   = ω[n-1]             (angular frequency - constant frequency model)

  Measurement model for a stationary sinusoid, with t measured from reset:
    v[n] = a_c cos(ω t[n]) + a_s sin(ω t[n]) + noise
    H = [cos(ω t), sin(ω t), t (-a_c sin(ω t) + a_s cos(ω t))]
  The last derivative includes the elapsed time because ω is a frequency
  parameter in rad/s. This is a first-order measurement linearization.
  Coefficients are constant in the process model. Frequency process noise
  is scaled by the sample interval. The model assumes a common phase origin
  and is intended for stationary or slowly varying sinusoids.

References
──────────
  Brown, R.G. & Hwang, P.Y.C. (1997). Introduction to Random Signals
  and Applied Kalman Filtering.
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


class LinearKalmanEstimator(BaseEstimator):
    """
    Linear Kalman Filter with state [a_c, a_s, ω].

    Estimates the in-phase and quadrature components of the signal
    along with the frequency. The measurement model is linearized
    around the current phase estimate to enable Kalman filtering.
    """

    SPEC = EstimatorSpec(
        name="LKF",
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
        return {"fs": 10_000.0, "q": 1.0, "r": 0.01}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="q",
                    default=1.0,
                    type="float",
                    range=(1e-4, 100.0, 8),
                    description=(
                        "Frequency diffusion variance in (rad/s)^2/s. Larger → faster adaptation "
                        "to frequency changes but noisier output."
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
        self._q = float(self._config.get("q", 1.0))
        self._r = float(self._config.get("r", 0.01))

        # State: [a_c, a_s, omega]
        # Initialize with zero signal and nominal frequency
        self._x = np.array(
            [0.0, 0.0, 2.0 * math.pi * self.NOMINAL_FREQ_HZ],
            dtype=float,
        )

        # Covariance (3x3)
        self._P = np.eye(3) * 10.0

        # For tracking phase (needed for measurement model linearization)
        self._phi_pred = 0.0  # predicted phase for next sample
        self._time_s = 0.0

        self._f_est = self.NOMINAL_FREQ_HZ
        self._n_samples: int = 0

    def structural_latency_samples(self) -> int:
        return int(self._fs / self.NOMINAL_FREQ_HZ)  # ≈ 1 fundamental cycle

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        self._n_samples += 1
        try:
            f = self._lkk_step(float(voltage))
        except Exception:
            return EstimatorOutput(frequency_hz=float("nan"), valid=False)

        # Amplitude from phasor components
        amplitude = math.sqrt(self._x[0] ** 2 + self._x[1] ** 2)

        valid = (
            math.isfinite(f)
            and self._n_samples > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= f <= self.MAX_VALID_FREQ_HZ
        )
        return EstimatorOutput(
            frequency_hz=f,
            valid=valid,
            phase_rad=self._phi_pred,  # Use predicted phase for consistency
            amplitude_pu=amplitude,
        )

    # ── Internal Linear Kalman Filter algorithm ────────────────────────────────

    def _lkk_step(self, v: float) -> float:
        Ts = self._Ts
        r = self._r
        x_pred = self._x.copy()
        a_c, a_s, omega = x_pred

        # Constant phasor coefficients and a frequency random walk.
        # q is the frequency diffusion variance per second in (rad/s)^2/s.
        Q = np.diag([0.0, 0.0, self._q * Ts])
        P_pred = self._P + Q
        P_pred = 0.5 * (P_pred + P_pred.T)

        # Anchor phase at reset. Differentiating omega*t gives t, not Ts.
        # A fixed phase origin lets the two coefficients encode initial phase.
        t = self._time_s
        phi = omega * t
        cos_phi = math.cos(phi)
        sin_phi = math.sin(phi)
        H = np.array(
            [
                cos_phi,
                sin_phi,
                t * (-a_c * sin_phi + a_s * cos_phi),
            ],
        )
        z_pred = a_c * cos_phi + a_s * sin_phi
        innov = v - z_pred
        S = float(H @ P_pred @ H) + r
        K = (P_pred @ H) / S
        self._x = x_pred + K * innov

        # Joseph form uses the same predicted covariance as the gain.
        IKH = np.eye(3) - np.outer(K, H)
        self._P = IKH @ P_pred @ IKH.T + np.outer(K, K) * r
        self._P = 0.5 * (self._P + self._P.T)

        omega_est = float(
            np.clip(
                self._x[2],
                2.0 * math.pi * self.MIN_VALID_FREQ_HZ,
                2.0 * math.pi * self.MAX_VALID_FREQ_HZ,
            ),
        )
        self._x[2] = omega_est
        self._time_s += Ts
        self._phi_pred = (omega_est * self._time_s) % (2.0 * math.pi)
        self._f_est = omega_est / (2.0 * math.pi)
        return self._f_est

    # Backward-compat
    def _step(self, v_sample: float) -> float:
        return self._lkk_step(float(v_sample))
