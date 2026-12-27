"""
estimators/monophasic/f0_pll/dsogi_fll.py

DSOGIFLLEstimator — Dual Second-Order Generalized Integrator FLL.

What this implementation estimates (docs/next/FLL292.md)
────────────────────────────────────────────────────────
The frequency estimate is that of a single SOGI cell.  SOGI-2 is integrated,
but neither the FLL error nor the normalisation reads its states, so it adds
cost and no harmonic rejection.  The published DSOGI uses the second cell for
the β component of a three-phase input, which a single-phase signal lacks.
The registry name is kept for the historical records.

The legacy adaptation divides by V² and omits the k·ω̂ factor of the
gain-normalised FLL.  The frequency error decays at gamma/(k·ω) per second, a
time constant of about 10.7 s with the defaults at 60 Hz.
adaptation_policy = "normalized-v1" restores the factor and uses a prewarped
trapezoidal SOGI, without the unused cell.  The default is "legacy-v1".

Algorithm
─────────
The DSOGI-FLL (Teodorescu, Liserre, Rodriguez 2011; Ciobotaru et al. 2006)
applies two SOGI cells in cascade to generate a pair of mutually orthogonal
signal estimates, and adapts the common
centre frequency via a normalised frequency-locked loop (FLL).

The FLL error is divided by the instantaneous signal energy, so its rate does
not depend on amplitude.  SOGI_FLL uses the half-cycle mean of the same energy.

Single-phase implementation (αβ pseudo-frame)
─────────────────────────────────────────────
For a single-phase input v[n] we construct the orthogonal pair (alpha, β) via
a single SOGI cell and treat qv (the SOGI quadrature output) as the β
signal.  The "dual" structure is achieved by applying a second SOGI cell
to qv to obtain an additional filtered quadrature signal qv_β:

  SOGI-1 processes v[n]:
    e₁[n]   = v[n] - v_alpha[n-1]
    v_alpha[n]  = v_alpha[n-1] + Ts·ω̂·( k·e₁[n] - qv_alpha[n-1])   (in-phase)
    qv_alpha[n] = qv_alpha[n-1] + Ts·ω̂·v_alpha[n-1]                  (quadrature)

  SOGI-2 processes qv_alpha[n]:
    e₂[n]   = qv_alpha[n] - v_β[n-1]
    v_β[n]  = v_β[n-1] + Ts·ω̂·( k·e₂[n] - qv_β[n-1])
    qv_β[n] = qv_β[n-1] + Ts·ω̂·v_β[n-1]

Amplitude-normalised FLL
────────────────────────
  This is the energy-normalised form of Golestan et al. (2018), eq. 8,
  DOI 10.1109/TPEL.2018.2808246.  An earlier version cited Teodorescu et al.
  (2011), eq. 4.29, which has not been checked against the book.

  The FLL error exploits the cross-product between the primary signal
  and the time-derivative of its SOGI estimate:
    ε_FLL[n] = e₁[n] · qv_alpha[n]      (equivalent to v * d(v_alpha)/dt proxy)

  Normalised adaptation:
    V²[n]   = v_α²[n] + qv_α²[n]     (instantaneous signal energy)
    ω̂[n]   = ω̂[n-1] - gamma · Ts · ε_FLL[n] / max(V²[n], δ)
    ω̂[n]   = clip(ω̂[n], ω_min, ω_max)

  Dividing by V² makes the convergence rate independent of input amplitude.
  The rate near lock is gamma/(k·ω), so here gamma is in rad·s⁻².

Comparison with SOGI-FLL
────────────────────────
  · SOGI-FLL (this repo): Heun SOGI, half-cycle energy, smoothed output.
  · DSOGI-FLL: forward-Euler SOGI, instantaneous energy, unsmoothed output.
  · Both: O(1) per sample, same structural latency (~1 cycle).

Parameters
──────────
    fs    — sampling frequency [Hz]
    k     — SOGI damping factor (√2 = 1.414 → critically damped)
    gamma — FLL adaptation gain: rad/s² under legacy-v1, 1/s under
            normalized-v1
    adaptation_policy — "legacy-v1" (default) or "normalized-v1"

References
──────────
  Teodorescu, R., Liserre, M., Rodriguez, P. (2011). Grid Converters for
  Photovoltaic and Wind Power Systems. Wiley-IEEE Press. §4.1.4.

  Ciobotaru, M., Teodorescu, R., Blaabjerg, F. (2006). "A New Single-Phase
  PLL Structure Based on Second Order Generalized Integrator." IEEE PESC,
  pp. 1511-1516.  DOI: 10.1109/PESC.2006.1712021

  Rodriguez, P., Luna, A., Ciobotaru, M., Teodorescu, R., Blaabjerg, F.
  (2006). "Advanced Grid Synchronization System for Power Converters under
  Unbalanced and Distorted Operating Conditions." IEEE IECON.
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
from openfreqbench.estimators.monophasic.f0_pll._normalized_fll import (
    NORMALIZED,
    adaptation_policy,
    normalized_step,
)

_TWO_PI = 2.0 * math.pi
_V2_MIN = 1e-6  # minimum energy denominator to prevent division by zero


class DSOGIFLLEstimator(BaseEstimator):
    """
    Single-cell SOGI-FLL with amplitude-normalised frequency adaptation.

    The second cell is integrated under legacy-v1 but never read by the
    estimate.  See the module docstring.

    Compared with the single SOGIFLLEstimator in this benchmark:
      · Energy is instantaneous instead of averaged over half a cycle.
      · The output frequency is not smoothed.
    """

    SPEC = EstimatorSpec(
        name="DSOGI_FLL",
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
        return {"fs": 10_000.0, "k": 1.414, "gamma": 50.0}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="k",
                    default=1.414,
                    type="float",
                    values=[0.5, 0.707, 1.0, 1.414, 2.0, 2.828],
                    description=(
                        "SOGI damping factor k.  √2 ≈ 1.414 is the critically "
                        "damped value.  Lower k → faster but more oscillatory; "
                        "higher k → slower but overdamped."
                    ),
                ),
                TuningParam(
                    name="gamma",
                    default=50.0,
                    type="float",
                    values=[5.0, 10.0, 20.0, 50.0, 100.0, 200.0],
                    description=(
                        "FLL adaptation gain: rad/s^2 under legacy-v1, 1/s "
                        "under normalized-v1.  Because the "
                        "FLL error is normalised by signal energy, gamma is "
                        "amplitude-invariant.  Increase for faster lock; "
                        "decrease to reduce noise sensitivity."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── lifecycle ──────────────────────────────────────────────────────────────

    def reconfigure(self, config: dict[str, Any]) -> None:
        # Reject invalid options before BaseEstimator updates the live config.
        adaptation_policy({**self._config, **config})
        nominal_frequency({**self._config, **config}, self.SPEC)
        super().reconfigure(config)

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        self._policy = adaptation_policy(self._config)
        self._previous: float = 0.0  # last input, read only by normalized-v1
        fs = float(self._config.get("fs", 10_000.0))
        self._fs = fs
        self._Ts = 1.0 / fs
        self._k = float(self._config.get("k", 1.414))
        self._gamma = float(self._config.get("gamma", 50.0))

        self._omega: float = _TWO_PI * self.NOMINAL_FREQ_HZ

        # SOGI-1 states: in-phase v_alpha, quadrature qv_alpha
        self._v_alpha: float = 0.0
        self._qv_alpha: float = 0.0

        # SOGI-2 states: filtered-quadrature v_β, qv_β
        self._v_beta: float = 0.0
        self._qv_beta: float = 0.0

        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._n_samples: int = 0

    def structural_latency_samples(self) -> int:
        fs = float(self._config.get("fs", 10_000.0))
        return int(fs / self.NOMINAL_FREQ_HZ)  # ≈ one fundamental cycle

    # ── core update ────────────────────────────────────────────────────────────

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        """
        Process one voltage sample and return the normalised-FLL frequency estimate.

        The FLL adaptation uses the amplitude-normalised cross-product error of
        SOGI-1.  Under legacy-v1 SOGI-2 is also updated, without being read.
        """
        self._n_samples += 1
        v = float(np.atleast_1d(voltage)[0])

        Ts = self._Ts
        omega = self._omega
        k = self._k

        if self._policy == NORMALIZED:
            self._v_alpha, self._qv_alpha, self._previous, self._omega = (
                normalized_step(
                    (self._v_alpha, self._qv_alpha, self._previous, omega),
                    v,
                    ts=Ts,
                    k=k,
                    gamma=self._gamma,
                    omega_min=_TWO_PI * self.MIN_VALID_FREQ_HZ,
                    omega_max=_TWO_PI * self.MAX_VALID_FREQ_HZ,
                )
            )
            return self._output(self._v_alpha**2 + self._qv_alpha**2, timestamp)

        # ── SOGI-1: tracks v[n] ───────────────────────────────────────────────
        e1 = v - self._v_alpha
        v_alpha_n = self._v_alpha + Ts * omega * (k * e1 - self._qv_alpha)
        qv_alpha_n = self._qv_alpha + Ts * omega * self._v_alpha

        # ── SOGI-2: tracks qv_alpha[n] (cascaded orthogonal cell) ─────────────────
        e2 = qv_alpha_n - self._v_beta
        v_beta_n = self._v_beta + Ts * omega * (k * e2 - self._qv_beta)
        qv_beta_n = self._qv_beta + Ts * omega * self._v_beta

        # ── Amplitude-normalised FLL ─────────────────────────────────────────
        # FLL error: cross-product of tracking error and quadrature output
        eps_fll = e1 * qv_alpha_n
        # Signal energy normalisation (removes amplitude dependence of gamma)
        V2 = v_alpha_n**2 + qv_alpha_n**2
        omega_new = float(
            np.clip(
                omega - self._gamma * Ts * eps_fll / max(V2, _V2_MIN),
                _TWO_PI * self.MIN_VALID_FREQ_HZ,
                _TWO_PI * self.MAX_VALID_FREQ_HZ,
            ),
        )

        # ── Commit state ──────────────────────────────────────────────────────
        self._v_alpha = v_alpha_n
        self._qv_alpha = qv_alpha_n
        self._v_beta = v_beta_n
        self._qv_beta = qv_beta_n
        self._omega = omega_new
        return self._output(V2, timestamp)

    def _output(self, energy: float, timestamp: float) -> EstimatorOutput:
        self._f_est = self._omega / _TWO_PI

        # Amplitude from energy of SOGI-1 outputs (√2 · RMS)
        amplitude = math.sqrt(max(0.0, energy))

        valid = (
            self._n_samples > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= self._f_est <= self.MAX_VALID_FREQ_HZ
        )
        return EstimatorOutput(
            frequency_hz=self._f_est,
            valid=valid,
            phase_rad=float(timestamp * self._omega % _TWO_PI),
            amplitude_pu=amplitude,
        )

    def _step(self, v_sample: float) -> float:
        return self.update(float(v_sample)).frequency_hz
