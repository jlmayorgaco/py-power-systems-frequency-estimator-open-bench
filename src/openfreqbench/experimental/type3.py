"""Causal Type-3 SOGI-PLL with a trapezoidal quadrature generator."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import EstimatorOutput, EstimatorSpec


class Type3SOGIPLL(BaseEstimator):
    """Estimate frequency on a uniform grid. Invalid rows remain visible."""

    SPEC = EstimatorSpec(
        name="Type3_SOGI_PLL_v1",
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
        return {"fs": 10000.0, "nominal_hz": 60.0, "pole_rad_s": 25.0}

    def reset(self) -> None:
        if set(self._config) != set(self.default_config()):
            raise ValueError("Unknown Type-3 parameter")
        self._fs = float(self._config["fs"])
        self._nominal = float(self._config["nominal_hz"])
        pole = float(self._config["pole_rad_s"])
        if (
            not math.isfinite(self._fs)
            or self._nominal not in (50.0, 60.0)
            or self._fs < 20 * self._nominal
            or not 0 < pole <= 80
        ):
            raise ValueError(
                "Expected 50 or 60 Hz, at least 20 samples per cycle and pole in (0,80]",
            )
        self._dt = 1 / self._fs
        self._w0 = math.tau * self._nominal
        self._lower = self._w0 - math.tau * 10.0
        self._upper = self._w0 + math.tau * 10.0
        self._kp, self._ki, self._k3 = 3 * pole, 3 * pole**2, pole**3
        self._startup = round(self._fs / self._nominal)
        self._zero_limit = max(2, round(self._startup / 4))
        self._clock: float | None = None
        self._clear()

    def _clear(self) -> None:
        self._a = self._b = self._prev = self._theta = 0.0
        self._omega = self._w0
        self._i1 = self._i2 = 0.0
        self._n_samples = self._zeros = 0
        self._gap = False

    def structural_latency_samples(self) -> int:
        return self._startup

    def update(self, voltage: float, timestamp: float | None = None) -> EstimatorOutput:
        """Consume one scalar voltage. A nonfinite value starts reacquisition."""
        v = float(voltage)
        now = (
            (0.0 if self._clock is None else self._clock + self._dt)
            if timestamp is None
            else float(timestamp)
        )
        if not math.isfinite(now) or (
            self._clock is not None
            and not math.isclose(
                now - self._clock,
                self._dt,
                abs_tol=self._dt * 1e-7,
                rel_tol=0.0,
            )
        ):
            raise ValueError("Expected a finite timestamp on the uniform sample grid")
        self._clock = now
        if not math.isfinite(v):
            self._clear()
            self._gap = True
            return EstimatorOutput(frequency_hz=math.nan, valid=False)
        self._zeros = self._zeros + 1 if abs(v) < 1e-12 else 0
        if self._zeros >= self._zero_limit or (self._gap and self._zeros):
            self._clear()
            self._gap = True
            return EstimatorOutput(frequency_hz=math.nan, valid=False)
        self._gap = False
        self._n_samples += 1
        # Trapezoid with omega from the previous update. Solve the 2x2 system.
        h = self._omega * self._dt / 2
        kh = math.sqrt(2) * h
        rhs_a = (1 - kh) * self._a + h * self._b + kh * (self._prev + v)
        rhs_b = self._b - h * self._a
        self._a = (rhs_a + h * rhs_b) / (1 + kh + h * h)
        self._b = rhs_b - h * self._a
        self._prev = v
        amplitude = math.hypot(self._a, self._b)
        if not math.isfinite(amplitude):
            self._clear()
            self._gap = True
            return EstimatorOutput(frequency_hz=math.nan, valid=False)
        theta = self._theta
        e = (self._a * math.cos(theta) - self._b * math.sin(theta)) / max(
            amplitude,
            1e-9,
        )
        i1 = self._i1 + self._dt * e
        i2 = self._i2 + self._dt * i1
        proposal = self._w0 + self._kp * e + self._ki * i1 + self._k3 * i2
        self._omega = max(self._lower, min(self._upper, proposal))
        saturated = self._omega != proposal
        if not saturated:
            self._i1, self._i2 = i1, i2
        self._theta = (theta + self._omega * self._dt + math.pi) % math.tau - math.pi
        return EstimatorOutput(
            frequency_hz=self._omega / math.tau,
            phase_rad=theta,
            valid=self._n_samples > self._startup
            and not saturated
            and amplitude >= 0.001,
            amplitude_pu=amplitude,
        )

    def run(self, v_array: NDArray[np.float64]) -> NDArray[np.float64]:
        """Fresh record, with acquisition and rejection represented by NaN."""
        v = np.asarray(v_array, dtype=float)
        if v.ndim == 2 and v.shape[1] == 1:
            v = v[:, 0]
        self.reset()
        _, f, ok = self.update_many(v, np.arange(len(v), dtype=np.float64) * self._dt)
        return np.where(ok, f, np.nan)

    def update_many(
        self,
        voltage: NDArray[np.float64],
        timestamps: NDArray[np.float64],
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
        """Continue a stream without resetting or changing its observation times."""
        v, t = np.asarray(voltage, dtype=float), np.asarray(timestamps, dtype=float)
        if v.ndim != 1 or t.shape != v.shape or not np.isfinite(t).all():
            raise ValueError("Expected one timestamp for each voltage sample")
        clock = t if self._clock is None else np.r_[self._clock, t]
        if not np.allclose(np.diff(clock), self._dt, atol=self._dt * 1e-7, rtol=0):
            raise ValueError("Expected a uniform grid continuous across chunks")
        frequency = np.empty_like(t)
        valid = np.empty(t.size, dtype=bool)
        for i in range(len(t)):
            item = self.update(float(v[i]), float(t[i]))
            frequency[i] = item.frequency_hz
            valid[i] = item.valid
        return t.copy(), frequency, valid
