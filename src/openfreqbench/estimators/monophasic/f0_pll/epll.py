"""
estimators/monophasic/f0_pll/epll.py

EPLLEstimator — Enhanced Phase-Locked Loop (EPLL).

Algorithm
─────────
The EPLL (Karimi-Ghartemani & Iravani 2004) minimises the instantaneous
quadratic error J = ½·ε²[n] where ε[n] = v[n] - A[n]·sin(θ[n]) using
three coupled stochastic gradient-descent loops:

    ε[n]  = v[n] - A[n-1]·sin(θ[n-1])               (tracking error)

    θ[n]  = θ[n-1] + ω[n-1]·Ts                        (VCO propagation)
           + μ_θ · ε[n] · A[n-1] · cos(θ[n-1])        (phase correction)

    A[n]  = A[n-1] + μ_A · ε[n] · sin(θ[n-1])         (amplitude LMS)

    ω[n]  = ω[n-1] + μ_ω · ε[n] · A[n-1] · cos(θ[n-1]) (frequency LMS)

The gradient terms ∂ε/∂θ = -A·cos(θ),  ∂ε/∂A = -sin(θ),
∂ε/∂ω ≈ -A·cos(θ)·Ts follow directly from differentiating J.

Stability analysis (Karimi-Ghartemani & Iravani 2004, Theorem 1):
  The three loops are stable when
    0 < μ_θ·A² < 2,   0 < μ_A < 2,   0 < μ_ω·A²·Ts < 2.
  For A ≈ 1 and Ts = 1/10000:
    μ_θ ∈ (0, 2),  μ_A ∈ (0, 2),  μ_ω ∈ (0, 20000).

Steady-state frequency bias: zero (unbiased gradient estimator for
sinusoidal steady state).  Dynamic lag is proportional to 1/μ_ω.

Parameters
──────────
    fs       — sampling frequency [Hz]
    mu_theta — phase adaptation step   (default 50.0 rad⁻¹)
    mu_A     — amplitude adaptation step (default 0.5 pu⁻¹)
    mu_omega — frequency adaptation step (default 800.0 rad⁻¹s⁻¹)

Implementation notes
────────────────────
  · θ is normalised modulo 2π after each step (reduces floating-point drift).
  · ω is clamped to [ω_min, ω_max] for robustness.
  · A is clamped to (0, A_max] to prevent sign inversion.
  · μ_ω is scaled internally by Ts for numerical consistency with
    the cited formulation (ω in rad/s, not rad/sample).

References
──────────
  Karimi-Ghartemani, M. & Iravani, M.R. (2004). "A method for
  synchronization of power electronic converters in polluted and
  variable-frequency environments." IEEE Trans. Power Systems,
  19(3), 1263-1270.  DOI: 10.1109/TPWRS.2004.825831

  Karimi-Ghartemani, M. (2014). "Universal Integrated Synchronization and
  Control for Single-Phase DC/AC Converters." IEEE Trans. Power Electronics,
  30(3), 1544-1557.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.nominal import nominal_frequency
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)

_TWO_PI = 2.0 * math.pi
_A_MAX = 5.0  # maximum amplitude clamp [pu]
_A_MIN = 1e-3  # minimum amplitude clamp (prevents ÷0 in stability bound)


class EPLLEstimator(BaseEstimator):
    """
    Enhanced Phase-Locked Loop (EPLL) — Karimi-Ghartemani & Iravani (2004).

    Simultaneously tracks amplitude A, phase θ, and frequency ω via three
    coupled LMS-gradient loops driven by the instantaneous error ε = v - A·sin(θ).

    Compared with SRF-PLL:
      · No SOGI quadrature generator required (self-contained).
      · Explicit amplitude estimate available at each sample.
      · Phase error ε directly reflects amplitude * phase mismatch.
      · Potentially faster amplitude tracking during transients.
    Compared with SOGI-FLL:
      · Less harmonic rejection (no orthogonal projection).
      · More tuning knobs (three step sizes vs. two).
    """

    SPEC = EstimatorSpec(
        name="EPLL",
        family="PLL",
        family_path="monophasic/f0_pll",
        complexity="O(1)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "mu_theta": 50.0, "mu_A": 0.5, "mu_omega": 800.0}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="mu_theta",
                    default=50.0,
                    type="float",
                    range=(1.0, 200.0, 8),
                    description=(
                        "Phase gradient step (rad⁻¹).  Controls phase lock "
                        "bandwidth.  Stability bound: μ_θ·A² < 2."
                    ),
                ),
                TuningParam(
                    name="mu_A",
                    default=0.5,
                    type="float",
                    range=(0.01, 2.0, 8),
                    description=(
                        "Amplitude gradient step (pu⁻¹).  Stability: μ_A < 2."
                    ),
                ),
                TuningParam(
                    name="mu_omega",
                    default=800.0,
                    type="float",
                    range=(10.0, 5000.0, 8),
                    description=(
                        "Frequency gradient step (rad⁻¹s⁻¹).  Governs "
                        "frequency convergence speed.  Stability: "
                        "μ_ω·A²·Ts < 2."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── lifecycle ──────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        fs = float(self._config.get("fs", 10_000.0))
        self._fs = fs
        self._Ts = 1.0 / fs
        self._mu_theta = float(self._config.get("mu_theta", 50.0))
        self._mu_A = float(self._config.get("mu_A", 0.5))
        # μ_ω is provided in rad⁻¹s⁻¹; internally we scale by Ts²
        # to obtain the per-sample update (ω is in rad/s)
        self._mu_omega = float(self._config.get("mu_omega", 800.0))

        self._omega: float = _TWO_PI * self.NOMINAL_FREQ_HZ
        self._theta: float = 0.0  # estimated phase [rad]
        self._A: float = 1.0  # estimated amplitude [pu]
        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._n_samples: int = 0

    def structural_latency_samples(self) -> int:
        # Convergence dominated by frequency loop; ~2 cycles to lock
        fs = float(self._config.get("fs", 10_000.0))
        return int(2 * fs / self.NOMINAL_FREQ_HZ)

    # ── core update ────────────────────────────────────────────────────────────

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        """
        Process one voltage sample and return the frequency estimate.

        All three state variables (θ, A, ω) are updated in a single pass,
        each driven by the same instantaneous error ε[n] = v[n] - A·sin(θ).
        """
        self._n_samples += 1
        v = float(np.atleast_1d(voltage)[0])

        A = self._A
        theta = self._theta
        omega = self._omega
        Ts = self._Ts

        sin_t = math.sin(theta)
        cos_t = math.cos(theta)

        # ── Instantaneous tracking error ──────────────────────────────────────
        eps = v - A * sin_t

        # ── Gradient corrections (Karimi-Ghartemani 2004, eqs. 6-8) ──────────
        # Phase: θ̇ ← μ_θ · ε · A · cos(θ)
        d_theta_grad = self._mu_theta * eps * A * cos_t

        # Amplitude: Ȧ ← μ_A · ε · sin(θ)
        A_new = float(
            np.clip(
                A + self._mu_A * eps * sin_t,
                _A_MIN,
                _A_MAX,
            ),
        )

        # Frequency: ω̇ ← μ_ω · ε · A · cos(θ)   [rad/s² · s → rad/s]
        omega_new = float(
            np.clip(
                omega + self._mu_omega * Ts * eps * A * cos_t,
                _TWO_PI * self.MIN_VALID_FREQ_HZ,
                _TWO_PI * self.MAX_VALID_FREQ_HZ,
            ),
        )

        # Phase: θ[n] = θ[n-1] + ω[n-1]·Ts + correction
        theta_new = (theta + omega * Ts + d_theta_grad * Ts) % _TWO_PI

        # ── Commit ────────────────────────────────────────────────────────────
        self._theta = theta_new
        self._A = A_new
        self._omega = omega_new
        self._f_est = omega_new / _TWO_PI

        valid = (
            self._n_samples > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= self._f_est <= self.MAX_VALID_FREQ_HZ
        )
        return EstimatorOutput(
            frequency_hz=self._f_est,
            valid=valid,
            phase_rad=theta_new,
            amplitude_pu=A_new,
        )

    def _step(self, v_sample: float) -> float:
        return self.update(float(v_sample)).frequency_hz
