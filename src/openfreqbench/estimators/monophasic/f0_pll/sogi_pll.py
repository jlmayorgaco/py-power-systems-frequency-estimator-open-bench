"""Single-phase SOGI-QSG with SRF phase detector and PI frequency loop.

This implementation is an adapted, independently packaged version of the
MIT-licensed P03 SOGI-PLL reference. See docs/next/validation/sogi_pll.md for
the exact source revision, attribution, and license notice.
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

_TWO_PI = 2.0 * math.pi


class SOGIPllEstimator(BaseEstimator):
    """SOGI orthogonal signal generator, normalized SRF phase error and PI loop."""

    SPEC = EstimatorSpec(
        name="SOGI_PLL",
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
            "nominal_hz": 60.0,
            "k_sogi": math.sqrt(2.0),
            "settling_time_s": 0.06,
            "kp_scale": 1.0,
            "ki_scale": 1.0,
            "output_smoothing": 0.015,
            "f_min_hz": None,
            "f_max_hz": None,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    "k_sogi",
                    math.sqrt(2.0),
                    "float",
                    values=[0.707, 1.0, 1.414, 2.0],
                ),
                TuningParam("settling_time_s", 0.06, "float", values=[0.03, 0.06, 0.1]),
                TuningParam(
                    "output_smoothing",
                    0.015,
                    "float",
                    values=[0.0, 0.015, 0.05],
                ),
            ],
            objective="RMSE_HZ",
        )

    def reset(self) -> None:
        self._fs = float(self._config.get("fs", 10_000.0))
        self._nominal_hz = float(self._config.get("nominal_hz", self.NOMINAL_FREQ_HZ))
        self._dt = 1.0 / self._fs
        self._k = float(self._config.get("k_sogi", math.sqrt(2.0)))
        settle_time = float(self._config.get("settling_time_s", 0.06))
        kp_scale = float(self._config.get("kp_scale", 1.0))
        ki_scale = float(self._config.get("ki_scale", 1.0))
        self._smooth_alpha = float(self._config.get("output_smoothing", 0.015))
        self._w_nom = _TWO_PI * self._nominal_hz
        self._f_min = float(
            self._config.get("f_min_hz") or self._nominal_hz - 10.0,
        )
        self._f_max = float(
            self._config.get("f_max_hz") or self._nominal_hz + 10.0,
        )
        if (
            not all(
                math.isfinite(value)
                for value in (
                    self._fs,
                    self._nominal_hz,
                    self._k,
                    settle_time,
                    kp_scale,
                    ki_scale,
                    self._smooth_alpha,
                    self._f_min,
                    self._f_max,
                )
            )
            or self._fs <= 0
            or self._nominal_hz <= 0
            or self._k <= 0
            or settle_time <= 0
            or kp_scale <= 0
            or ki_scale <= 0
            or not 0 <= self._smooth_alpha <= 1
            or not self._f_min < self._nominal_hz < self._f_max
        ):
            raise ValueError("Invalid SOGI-PLL configuration")

        # Second-order loop gains parameterized by the declared settling time.
        zeta = 1.0 / math.sqrt(2.0)
        wn = 4.0 / (zeta * settle_time)
        self._kp = 2.0 * zeta * wn * kp_scale
        self._ki = wn**2 * ki_scale
        self._w_min = _TWO_PI * self._f_min
        self._w_max = _TWO_PI * self._f_max

        # For a sine input at phase zero, this is the steady-state quadrature
        # orientation of the SOGI integrator state used by the reference.
        self._theta = -0.5 * math.pi
        self._pll_integral = 0.0
        self._v_alpha = 0.0
        self._x_beta = -1.0 / self._w_nom
        self._omega = self._w_nom
        self._f_out = self._nominal_hz
        self._n_samples = 0

    def structural_latency_samples(self) -> int:
        """Return one nominal cycle as an explicit startup-validity interval."""
        return max(1, round(self._fs / self._nominal_hz))

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        del timestamp  # Phase is integrated causally from the sampled waveform.
        self._n_samples += 1
        sample = float(np.atleast_1d(voltage)[0])
        omega = self._omega

        # Forward-Euler discretization of the second-order generalized integrator.
        dot_alpha = (
            -self._k * omega * self._v_alpha
            - omega**2 * self._x_beta
            + self._k * omega * sample
        )
        dot_x_beta = self._v_alpha
        self._v_alpha += self._dt * dot_alpha
        self._x_beta += self._dt * dot_x_beta
        v_beta = omega * self._x_beta

        sin_theta, cos_theta = math.sin(self._theta), math.cos(self._theta)
        v_q = -self._v_alpha * sin_theta + v_beta * cos_theta
        amplitude = math.hypot(self._v_alpha, v_beta)
        error = v_q / max(amplitude, 1e-9)

        integral_candidate = self._pll_integral + self._ki * self._dt * error
        omega_candidate = self._w_nom + self._kp * error + integral_candidate
        omega_clamped = float(np.clip(omega_candidate, self._w_min, self._w_max))
        if omega_candidate == omega_clamped:
            self._pll_integral = integral_candidate
        self._omega = omega_clamped
        self._theta = (
            self._theta + self._dt * self._omega + math.pi
        ) % _TWO_PI - math.pi

        raw_frequency = self._omega / _TWO_PI
        if self._smooth_alpha:
            self._f_out = (
                1.0 - self._smooth_alpha
            ) * self._f_out + self._smooth_alpha * raw_frequency
        else:
            self._f_out = raw_frequency
        valid = self._n_samples > self.structural_latency_samples()
        return EstimatorOutput(
            frequency_hz=self._f_out,
            valid=valid,
            phase_rad=self._theta,
            amplitude_pu=amplitude,
        )

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self.update(float(np.atleast_1d(v_sample)[0])).frequency_hz
