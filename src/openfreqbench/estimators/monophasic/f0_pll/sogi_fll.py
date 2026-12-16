"""
estimators/monophasic/f0_pll/sogi_fll.py

SOGIFLLEstimator — Second-Order Generalized Integrator Frequency-Locked Loop.

Algorithm
─────────
The SOGI-FLL uses a Second-Order Generalized Integrator (SOGI) as a
quadrature signal generator (QSG) coupled with a frequency-locked loop
(FLL) that adapts the centre frequency so that the SOGI output tracks
the input fundamental.

SOGI state equations (continuous-time):
    v_alphȧ = ω̂ · ( k·e - v_β )        (in-phase output)
    v_β̇ = ω̂ · v_alpha                   (quadrature output, 90° lag)
    e    = v - v_alpha                    (tracking error)

At resonance (ω̂ → ω_true), v_alpha → v(t) and v_β → -V·cos(ωt),
providing the orthogonal pair needed for amplitude and phase estimation.

FLL adaptation (Teodorescu 2011, §4.1):
    The frequency update exploits the sign of the cross-product
    e[n]·v_β[n], which is positive when ω̂ < ω_true and negative
    when ω̂ > ω_true:

        ω̂[n] = ω̂[n-1] + gamma · (v[n] - v_alpha[n]) · v_β[n] · Ts

    Note: this is the *unnormalised* FLL — convergence speed depends
    on signal amplitude.  For amplitude-invariant adaptation see
    DSOGIFLLEstimator (dsogi_fll.py).

Discretisation
──────────────
This implementation uses a Heun (predictor-corrector) method for the
SOGI states, providing second-order accuracy without the complexity
of a full RK4 integrator:

    Predictor:  x̃[n] = x[n-1] + Ts·f(x[n-1], u[n])
    Corrector:  x[n] = x[n-1] + Ts/2·( f(x[n-1], u[n]) + f(x̃[n], u[n]) )

Amplitude estimation is obtained from the instantaneous signal energy:
    V² = v_α² + v_β²     →     A = √(V²)

Frequency output is smoothed with a one-cycle moving average to reduce
jitter from the FLL adaptation noise.

Parameters
──────────
    fs      — sampling frequency [Hz]
    k_gain  — SOGI damping factor (√2 ≈ 1.414 → critically damped)
    gamma   — FLL adaptation gain [rad/s]

References
──────────
  Teodorescu, R., Liserre, M., Rodriguez, P. (2011). Grid Converters for
  Photovoltaic and Wind Power Systems. Wiley-IEEE Press. §4.1.

  Rodriguez, P., Luna, A., Ciobotaru, M., Teodorescu, R., Blaabjerg, F.
  (2006). "Advanced Grid Synchronization System for Power Converters under
  Unbalanced and Distorted Operating Conditions." IEEE IECON.

  Ciobotaru, M., Teodorescu, R., Blaabjerg, F. (2006). "A New Single-Phase
  PLL Structure Based on Second Order Generalized Integrator." IEEE PESC,
  pp. 1511-1516.  DOI: 10.1109/PESC.2006.1712021
"""

from __future__ import annotations

from collections import deque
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

_TWO_PI = 2.0 * math.pi


class SOGIFLLEstimator(BaseEstimator):
    """
    SOGI Frequency-Locked Loop (unnormalised FLL).

    Uses a single SOGI cell as quadrature signal generator and adapts
    the centre frequency via a sign-error cross-product FLL.

    Compared with SRF-PLL:
      · Simpler tuning (gamma vs Kp + Ki).
      · No PI integrator → no windup concern.
      · Phase estimate less accurate (no explicit VCO).
      · Amplitude-bandwidth coupling (unnormalised gain).
    Compared with DSOGI-FLL:
      · Single SOGI cell → lower per-sample cost.
      · Worse harmonic rejection (no cascade).
      · gamma is amplitude-dependent (unnormalised).
    """

    SPEC = EstimatorSpec(
        name="SOGI_FLL",
        family="PLL",
        family_path="monophasic/f0_pll",
        complexity="O(1)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
        is_three_phase=False,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {
            "fs": 10_000.0,
            "k_gain": 1.414,
            "gamma": 50.0,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="k_gain",
                    default=1.414,
                    type="float",
                    values=[0.707, 1.0, 1.414, 2.0],
                    description=(
                        "SOGI damping factor k.  √2 ≈ 1.414 is critically damped. "
                        "Lower k → faster but more oscillatory; "
                        "higher k → slower but overdamped."
                    ),
                ),
                TuningParam(
                    name="gamma",
                    default=50.0,
                    type="float",
                    values=[10.0, 50.0, 100.0, 150.0],
                    description=(
                        "FLL adaptation gain [rad/s].  Governs frequency "
                        "convergence speed.  Increase for faster lock; "
                        "decrease to reduce noise sensitivity."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── lifecycle ──────────────────────────────────────────────────────────────

    def reset(self) -> None:
        fs = float(self._config.get("fs", 10_000.0))
        self._fs = fs
        self._dt = 1.0 / fs
        self._k = float(self._config.get("k_gain", 1.414))
        self._gamma = float(self._config.get("gamma", 50.0))

        self._omega: float = _TWO_PI * self.NOMINAL_FREQ_HZ
        self._v_alpha: float = 0.0  # in-phase SOGI output
        self._v_beta: float = 0.0  # quadrature SOGI output

        # One-cycle moving average for frequency smoothing
        self._smooth_win: int = max(1, int(fs / self.NOMINAL_FREQ_HZ))
        self._f_buf: deque[float] = deque(maxlen=self._smooth_win)

        # Half-cycle magnitude smoothing buffer
        _half = max(1, int(fs / self.NOMINAL_FREQ_HZ / 2))
        self._mag_buf: deque[float] = deque([0.5], maxlen=_half)

        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._n_samples: int = 0

    def structural_latency_samples(self) -> int:
        return self._smooth_win  # ≈ one fundamental cycle

    # ── core update ────────────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        """
        Process one voltage sample and return the frequency estimate.

        Uses Heun (predictor-corrector) integration for the SOGI states
        and a sign-error cross-product FLL for frequency adaptation.
        """
        self._n_samples += 1
        z = float(np.atleast_1d(voltage)[0])

        dt = self._dt
        k = self._k
        omega = self._omega

        e = z - self._v_alpha

        # ── Heun (predictor-corrector) integration for SOGI states ─────────
        # Predictor step
        v_alpha_pred = self._v_alpha + dt * (omega * e * k - omega * self._v_beta)
        v_beta_pred = self._v_beta + dt * (omega * self._v_alpha)

        # Corrector step (average of slopes)
        e_pred = z - v_alpha_pred
        dot_alpha = 0.5 * (
            (omega * e * k - omega * self._v_beta)
            + (omega * e_pred * k - omega * v_beta_pred)
        )
        dot_beta = 0.5 * (omega * self._v_alpha + omega * v_alpha_pred)

        self._v_alpha += dt * dot_alpha
        self._v_beta += dt * dot_beta

        # ── Amplitude from instantaneous energy ───────────────────────────
        mag_sq = self._v_alpha**2 + self._v_beta**2
        self._mag_buf.append(mag_sq)
        mag_avg = float(np.mean(self._mag_buf))
        if mag_avg < 1e-4:
            mag_avg = 1e-4

        # ── FLL adaptation (unnormalised cross-product) ───────────────────
        # w_dot = -gamma · e · v_β / V²  (sign-error rule)
        w_dot = -self._gamma * (z - self._v_alpha) * self._v_beta / mag_avg
        self._omega += w_dot * self._dt
        self._omega = float(
            np.clip(
                self._omega,
                _TWO_PI * self.MIN_VALID_FREQ_HZ,
                _TWO_PI * self.MAX_VALID_FREQ_HZ,
            ),
        )

        # ── Frequency output (one-cycle moving average) ───────────────────
        f_inst = self._omega / _TWO_PI
        self._f_est = f_inst
        self._f_buf.append(f_inst)

        valid = (
            self._n_samples > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= self._f_est <= self.MAX_VALID_FREQ_HZ
        )
        f_out = float(np.mean(self._f_buf)) if valid else self._f_est

        return EstimatorOutput(
            frequency_hz=f_out,
            valid=valid,
            phase_rad=(timestamp * self._omega) % _TWO_PI,
            amplitude_pu=math.sqrt(max(0.0, mag_avg)),
        )

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self.update(v_sample).frequency_hz
