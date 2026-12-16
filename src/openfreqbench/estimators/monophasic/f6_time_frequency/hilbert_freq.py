"""
estimators/monophasic/f6_time_frequency/hilbert_freq.py

HilbertFrequencyEstimator — instantaneous frequency via Hilbert transform.

Algorithm sketch
─────────────────
  1. Compute the analytic signal z[n] = v[n] + j·H{v}[n] using the
     Hilbert transform (or FIR approximation for causal operation).
  2. Instantaneous phase: φ[n] = angle(z[n]).
  3. Instantaneous frequency: f[n] = Δφ[n] / (2π·Ts).
  4. Optional low-pass filter on f[n] for noise suppression.

References
──────────
  Boashash, B. (1992). "Estimating and interpreting the instantaneous
  frequency of a signal." Proc. IEEE, 80(4), 520-568.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.common.types import (
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.estimators.monophasic._causal_window import CausalWindowEstimator


class HilbertFrequencyEstimator(CausalWindowEstimator):
    """Hilbert-transform instantaneous frequency estimator."""

    SPEC = EstimatorSpec(
        name="Hilbert_IF",
        family="TimeFrequency",
        family_path="monophasic/f6_time_frequency",
        complexity="O(N·S)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "fir_order": 63, "smoothing_win": 10, "hop_size": 16}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="fir_order",
                    default=63,
                    type="int",
                    values=[31, 63, 127, 255],
                    description="Analytic FIR order on the boxcar-averaged sample grid.",
                ),
                TuningParam(
                    name="smoothing_win",
                    default=10,
                    type="int",
                    values=[1, 5, 10, 20, 50],
                    description="Number of raw phase increments to average.",
                ),
            ],
            objective="RMSE_HZ",
        )

    def _configure(self) -> int:
        order = self._integer("fir_order", 31, 1023)
        if order % 2 == 0:
            raise ValueError("fir_order must be odd for the half-sample FIR")
        smoothing = self._integer("smoothing_win", 1, 256)
        # Average consecutive groups before applying a narrow-band Hilbert pair.
        # At 10 kHz this gives a 64-tap filter a 64 ms aperture.
        stride = max(1, round(self._fs / 1000))
        length = (order + 1) * stride
        if self._fs <= 200 or length > 65_536:
            raise ValueError(
                "fs must exceed 200 Hz and give at most 65536 FIR input samples",
            )
        t = (np.arange(order + 1) - order / 2) * (stride / self._fs)
        # Window the ideal analytic bandpass impulse response (20 to 100 Hz).
        prototype = np.sinc(80 * t) * np.kaiser(order + 1, 10)
        taps = prototype * np.exp(2j * np.pi * 60 * t)
        self._kernel = np.repeat(taps, stride) * (2 / (stride * prototype.sum()))
        return length + smoothing

    def _estimate(self, frame: NDArray[np.float64]) -> float:
        # Correlation conjugates the complex taps. Each output consumes a
        # complete, equally delayed FIR window, one raw sample apart.
        analytic = np.correlate(frame, self._kernel, mode="valid")
        if np.min(np.abs(analytic)) < 0.1:
            return float("nan")
        phase_steps = np.angle(analytic[1:] * np.conj(analytic[:-1]))
        return float(np.mean(phase_steps) * (self._fs / (2 * np.pi)))
