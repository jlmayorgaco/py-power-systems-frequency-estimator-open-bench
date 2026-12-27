"""
estimators/monophasic/f3_recursive/interp_zero_crossing.py

Interpolated Zero-Crossing (IZC) Frequency Estimator
=====================================================

Algorithm
---------
The zero-crossing method estimates instantaneous frequency from the time
interval between successive positive-going zero crossings of the waveform.
This implementation supports two sub-sample interpolation schemes to refine
the crossing location beyond the discrete sample grid:

Linear interpolation (default)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Given samples v[n-1] < 0 and v[n] ≥ 0 (sign change), the crossing time is:

    t_cross = (n-1) + |v[n-1]| / (|v[n-1]| + v[n])   [samples]

This is exact for straight-line segments and is equivalent to the linear
root of the line through (n-1, v[n-1]) and (n, v[n]).

Parabolic interpolation
~~~~~~~~~~~~~~~~~~~~~~~
Uses three samples [v[n-2], v[n-1], v[n]] to fit a second-degree polynomial
and finds its root analytically.  For a smoothly varying sinusoid this
reduces interpolation error from O(Ts²) to O(Ts⁴).

Given the sign change between n-1 and n, fit:

    p(τ) = a τ² + b τ + c,   τ = 0 at n-1

    c = v[n-1]
    b = (v[n] - v[n-2]) / 2
    a = (v[n] + v[n-2] - 2 v[n-1]) / 2

Discriminant: Δ = b² - 4 a c
If Δ < 0 (no real root near crossing — degenerate), fall back to linear.
Take the root nearest to τ = 0.5:

    τ* = (-b ± √Δ) / (2a)

    t_cross = (n-1) + τ*   [samples]

Frequency estimation
~~~~~~~~~~~~~~~~~~~~
Frequency is derived from consecutive positive zero-crossing intervals:

    f̂ = fs / (t_cross[k] - t_cross[k-1])

A length-``filter_win`` moving average pre-filter is applied before crossing
detection to suppress high-frequency noise.  Estimates are held constant
between crossings (zero-order hold).

Latency: (filter_win - 1)/2 + fs / f_nom samples

References
----------
.. [1] Eckmann, J. P., Kamphorst, S. O., Ruelle, D., & Ciliberto, S. (1986).
       Liapunov exponents from time series. *Physical Review A*, 34(6),
       4971-4979. (zero-crossing analysis)

.. [2] Jacobsen, E., & Lyons, R. (2003). "The sliding DFT." *IEEE Signal
       Processing Magazine*, 20(2), 74-80.

.. [3] Testa, A., Akram, M. F., Burch, R., et al. (2007). "Interharmonics:
       theory and modeling." *IEEE Trans. Power Delivery*, 22(4), 2335-2348.

.. [4] Romano, P., & Paolone, M. (2014). "Enhanced interpolated-DFT for
       synchrophasor estimation in FPGAs." *IEEE Trans. Instrumentation and
       Measurement*, 63(12), 2824-2836.

.. [5] Smith, J. O. (2007). *Mathematics of the Discrete Fourier Transform*
       (DFT). W3K Publishing. (interpolation of discrete samples)
"""

from __future__ import annotations

from collections import deque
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

_EPSILON = 1e-12


class InterpolatedZeroCrossingEstimator(BaseEstimator):
    """
    Sub-sample interpolated zero-crossing frequency estimator.

    Supports ``"linear"`` and ``"parabolic"`` interpolation modes.
    Linear is faster and identical to the canonical ZeroCrossing estimator
    in the limit.  Parabolic reduces interpolation bias on smooth sinusoids.

    Complexity: O(W) per sample (moving-average filter width W).
    Latency:    (filter_win - 1)/2 + fs / f_nom samples.
    """

    SPEC = EstimatorSpec(
        name="IZC",
        family="Recursive",
        family_path="monophasic/f3_recursive",
        complexity="O(W)",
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
            "interpolation": "linear",
            "filter_win": 5,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="filter_win",
                    default=5,
                    type="int",
                    values=[1, 3, 5, 7, 11, 15, 25],
                    description=(
                        "Moving-average pre-filter window (samples). "
                        "Larger → noise rejection, higher latency."
                    ),
                ),
                TuningParam(
                    name="interpolation",
                    default="linear",
                    type="categorical",
                    values=["linear", "parabolic"],
                    description=(
                        "Sub-sample interpolation order at zero crossing. "
                        "'parabolic' reduces O(Ts²) bias to O(Ts⁴) for smooth signals."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        self._fs: float = float(self._config.get("fs", 10_000.0))
        self._win_len: int = max(1, int(self._config.get("filter_win", 5)))
        self._mode: str = str(self._config.get("interpolation", "linear"))

        # Moving-average buffer
        self._ma_buf: deque[float] = deque(maxlen=self._win_len)

        # Keep last 3 filtered values for parabolic interpolation
        self._v_hist: deque[float] = deque([0.0, 0.0, 0.0], maxlen=3)

        self._prev_sign: int = 0  # sign of the previous filtered sample
        self._total: int = 0  # total samples processed
        self._last_cross: float = 0.0  # sample index of last zero crossing
        self._has_cross: bool = False  # at least one crossing seen
        self._f_est: float = self.NOMINAL_FREQ_HZ

    def structural_latency_samples(self) -> int:
        return int((self._win_len - 1) / 2.0 + self._fs / self.NOMINAL_FREQ_HZ)

    # ── Public interface ───────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        self._process(float(np.atleast_1d(voltage)[0]))
        valid = (
            self._has_cross
            and self._total > self.structural_latency_samples()
            and self.MIN_VALID_FREQ_HZ <= self._f_est <= self.MAX_VALID_FREQ_HZ
        )
        return EstimatorOutput(frequency_hz=self._f_est, valid=valid)

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self.update(v_sample).frequency_hz

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _process(self, v: float) -> None:
        """Process one raw sample through MA filter and crossing detector."""
        self._ma_buf.append(v)
        v_filt = sum(self._ma_buf) / len(self._ma_buf)

        # Maintain 3-sample history for parabolic interpolation
        self._v_hist.append(v_filt)

        curr_sign = 1 if v_filt >= 0.0 else -1
        if self._total > 0 and curr_sign > self._prev_sign:
            # Positive-going zero crossing between sample (total-1) and total
            self._handle_crossing()

        self._prev_sign = curr_sign
        self._total += 1

    def _handle_crossing(self) -> None:
        """Compute sub-sample crossing time and update frequency estimate."""
        # v_hist[-3], v_hist[-2], v_hist[-1] correspond to n-2, n-1, n
        v_nm2 = self._v_hist[-3]  # two samples back
        v_nm1 = self._v_hist[-2]  # previous sample (negative)
        v_n = self._v_hist[-1]  # current sample (non-negative)

        n = self._total  # current (0-based) sample index

        if self._mode == "parabolic" and len(self._v_hist) == 3:
            delta = self._parabolic_root(v_nm2, v_nm1, v_n)
        else:
            delta = self._linear_root(v_nm1, v_n)

        cross = (n - 1) + delta  # fractional sample index of crossing

        if self._has_cross:
            interval = cross - self._last_cross
            if interval > _EPSILON:
                f_new = self._fs / interval
                if self.MIN_VALID_FREQ_HZ < f_new < self.MAX_VALID_FREQ_HZ:
                    self._f_est = f_new

        self._last_cross = cross
        self._has_cross = True

    @staticmethod
    def _linear_root(v_prev: float, v_curr: float) -> float:
        """Fractional offset τ ∈ [0, 1] from the previous sample to zero."""
        denom = abs(v_prev) + abs(v_curr)
        if denom < _EPSILON:
            return 0.5
        return abs(v_prev) / denom

    @staticmethod
    def _parabolic_root(v_nm2: float, v_nm1: float, v_n: float) -> float:
        """
        Fit parabola through (0, v_nm2), (1, v_nm1), (2, v_n) relative to n-2.
        The sign change is between local indices 1 and 2 (i.e. between v_nm1 and v_n).
        Return τ ∈ [1, 2] (offset from n-2), so crossing index offset from n-1 = τ - 1.
        Fall back to linear if discriminant is negative or no root in [1, 2].
        """
        # Fit: p(τ) = a·τ² + b·τ + c at τ=0,1,2
        c = v_nm2
        b = (-3.0 * v_nm2 + 4.0 * v_nm1 - v_n) / 2.0  # finite-diff first deriv at 0
        a = (v_nm2 - 2.0 * v_nm1 + v_n) / 2.0

        # Alternative (Newton forward difference — cleaner for equally-spaced pts):
        # c = v_nm2
        # b = v_nm1 - v_nm2
        # a = (v_n - 2*v_nm1 + v_nm2) / 2

        # Quadratic: a·τ² + b·τ + c = 0  (we want root near τ ≈ 1.5)
        if abs(a) < _EPSILON:
            # Degenerate: linear case
            return 1.0 + InterpolatedZeroCrossingEstimator._linear_root(v_nm1, v_n)

        disc = b * b - 4.0 * a * c
        if disc < 0.0:
            return 1.0 + InterpolatedZeroCrossingEstimator._linear_root(v_nm1, v_n)

        sq = math.sqrt(disc)
        r1 = (-b - sq) / (2.0 * a)
        r2 = (-b + sq) / (2.0 * a)

        # Select root in [1, 2]
        candidates = [r for r in (r1, r2) if 1.0 <= r <= 2.0]
        if not candidates:
            return 1.0 + InterpolatedZeroCrossingEstimator._linear_root(v_nm1, v_n)

        # Return the root closest to 1.5 (expected crossing midpoint)
        best = min(candidates, key=lambda r: abs(r - 1.5))
        return best
