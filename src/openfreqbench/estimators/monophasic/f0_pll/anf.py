"""
estimators/monophasic/f0_pll/anf.py

ANFEstimator — Adaptive Notch Filter (ANF) frequency estimator.

Algorithm
─────────
Second-order IIR notch filter with pseudogradient frequency adaptation
in direct form II. The phase increment is θ = ω̂/fs radians per sample.

Notch transfer function in the z-domain:
    H(z) = (1 - 2c·z⁻¹ + z⁻²) / (1 - 2r·c·z⁻¹ + r²·z⁻²),   c ≜ cos(θ)

Direct-form II state equations (one multiply-accumulate unit cell):
    w[n]  = v[n] + 2r·c·w[n-1] - r²·w[n-2]
    y[n]  = w[n] - 2c·w[n-1] + w[n-2]          ← notch output

At resonance (ω̂ → ω_true), the notch annihilates the fundamental and
y[n] → noise floor.  The reconstructed fundamental is x[n] = v[n] - y[n].

Pseudogradient descent with the gain specified in angular frequency units:
    ∂y[n]/∂θ ≈ 2 sin(θ[n-1]) · w[n-1]        (pseudogradient)
    ω̂[n] = ω̂[n-1] - μ · y[n] · ∂y[n]/∂θ
           = ω̂[n-1] - μ · y[n] · 2 sin(θ[n-1]) · w[n-1]
    ω̂[n] = clip(ω̂[n], ω_min, ω_max)

Amplitude estimation uses a first-order IIR on the instantaneous energy
of the reconstructed signal x[n]:
    E[n] = (1 - alpha_E)·E[n-1] + alpha_E · x[n]²      (alpha_E ~ 1 / (3·T₀·fₛ))
    A[n] = √(2·E[n])                             (RMS-to-peak, sinusoidal)

Parameters
──────────
    fs  — sampling frequency [Hz]
    mu  — pseudogradient step size (0.05 appropriate at fₛ = 10 kHz)
    r   — pole radius controlling the notch bandwidth:
           3-dB bandwidth ≈ (1-r)·fₛ/π  [Hz], for r close to 1
           r = 0.98 → ~64 Hz;  r = 0.995 → ~16 Hz
         It also sets the adaptation speed: the gradient uses w[n-1], whose
         resonant gain grows as r → 1, and μ is not normalised for it.

Complexity  O(1) per sample.

References
──────────
  Regalia, P.A. (1991). "An improved lattice-based adaptive IIR notch filter."
  IEEE Transactions on Signal Processing, 39(9), 2124-2128.
  DOI: 10.1109/78.134383

  Nehorai, A. (1985). "A minimal parameter adaptive notch filter with
  constrained poles and zeros." IEEE Trans. ASSP, 33(4), 983-996.

  Mojiri, M., Karimi-Ghartemani, M., Bakhshai, A. (2007). "Processing of
  harmonics and interharmonics using an adaptive notch filter."
  IEEE Trans. Power Delivery, 22(2), 1009-1018.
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


class ANFEstimator(BaseEstimator):
    """
    Adaptive Notch Filter (ANF) frequency estimator (Regalia 1991).

    The IIR notch is centred at ω̂; the pseudogradient rule steers ω̂ so
    that the notch output y[n] converges to zero.  The reconstructed
    fundamental x[n] = v[n] - y[n] is used for amplitude estimation.

    Key trade-off at fixed μ: pole radius r sets the notch width and, through
    the unnormalised gradient, the effective adaptation gain.
      · Higher r  → narrower notch, faster initial response, more frequency
                    noise, longer ringing for r ≥ 0.99.
      · Lower  r  → wider notch, slower response, less frequency noise.
    Tune r and μ together.
    """

    SPEC = EstimatorSpec(
        name="ANF",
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
        return {"fs": 10_000.0, "mu": 0.05, "r": 0.98}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="mu",
                    default=0.05,
                    type="float",
                    range=(1e-5, 0.1, 10),
                    description=(
                        "Pseudogradient step size.  Governs convergence speed "
                        "vs. noise sensitivity.  Increase for faster lock; "
                        "decrease to reduce frequency jitter."
                    ),
                ),
                TuningParam(
                    name="r",
                    default=0.98,
                    type="float",
                    values=[0.90, 0.95, 0.98, 0.99, 0.995],
                    description=(
                        "Notch pole radius.  r closer to 1 gives a narrower notch "
                        "but, at fixed mu, a larger effective adaptation gain: "
                        "faster initial response, more frequency noise and, for "
                        "r ≥ 0.99, longer ringing.  Tune together with mu."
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
        self._mu = float(self._config.get("mu", 0.05))
        self._r = float(self._config.get("r", 0.98))

        self._omega: float = _TWO_PI * self.NOMINAL_FREQ_HZ  # ω̂ [rad/s]

        # Direct-form II delay elements
        self._w1: float = 0.0  # w[n-1]
        self._w2: float = 0.0  # w[n-2]

        # First-order IIR energy tracker for amplitude (time constant ≈ 3·T₀)
        self._alpha_E: float = 1.0 / max(1.0, 3.0 * fs / self.NOMINAL_FREQ_HZ)
        self._E: float = 0.5  # E ≈ A²/2; initialise at A=1

        self._n_samples: int = 0
        self._f_est: float = self.NOMINAL_FREQ_HZ

    def structural_latency_samples(self) -> int:
        # Notch + energy tracker require ~3 fundamental cycles to settle
        fs = float(self._config.get("fs", 10_000.0))
        return int(3 * fs / self.NOMINAL_FREQ_HZ)

    # ── core update ────────────────────────────────────────────────────────────

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        """
        Process one voltage sample and return the frequency estimate.

        The notch frequency ω̂ is updated each sample via the pseudogradient
        rule; no block processing or look-ahead is used (strictly causal).
        """
        self._n_samples += 1
        v = float(np.atleast_1d(voltage)[0])

        r = self._r
        c = math.cos(self._omega / self._fs)
        s = math.sin(self._omega / self._fs)

        # ── Step 1: IIR notch filter (direct-form II) ─────────────────────────
        w_n = v + 2.0 * r * c * self._w1 - r * r * self._w2  # inner state
        y_n = w_n - 2.0 * c * self._w1 + self._w2  # notch output
        x_n = v - y_n  # reconstructed fundamental

        # ── Step 2: pseudogradient frequency adaptation ───────────────────────
        # The derivative of -2 cos(θ) w[n-1] has positive sign.
        omega_new = self._omega - self._mu * y_n * 2.0 * s * self._w1
        omega_new = float(
            np.clip(
                omega_new,
                _TWO_PI * self.MIN_VALID_FREQ_HZ,
                _TWO_PI * self.MAX_VALID_FREQ_HZ,
            ),
        )

        # ── Step 3: amplitude from instantaneous energy ───────────────────────
        self._E += self._alpha_E * (x_n * x_n - self._E)
        amplitude = math.sqrt(max(0.0, 2.0 * self._E))

        # ── Commit state ──────────────────────────────────────────────────────
        self._w2 = self._w1
        self._w1 = w_n
        self._omega = omega_new
        self._f_est = omega_new / _TWO_PI

        valid = (
            self._n_samples > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= self._f_est <= self.MAX_VALID_FREQ_HZ
        )
        return EstimatorOutput(
            frequency_hz=self._f_est,
            valid=valid,
            phase_rad=float(timestamp * omega_new % _TWO_PI),
            amplitude_pu=amplitude,
        )

    def _step(self, v_sample: float) -> float:
        return self.update(float(v_sample)).frequency_hz
