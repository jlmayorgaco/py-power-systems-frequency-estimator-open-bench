"""
estimators/monophasic/f2_window/goertzel.py

Goertzel Algorithm Frequency Estimator with Jacobsen Interpolation
===================================================================

Algorithm
---------
The Goertzel algorithm efficiently computes a single DFT coefficient via a
second-order IIR filter, avoiding a full FFT when only one (or a few) bins
are needed.  Here it evaluates three adjacent bins near the nominal frequency
and applies Jacobsen's interpolation to achieve sub-bin frequency resolution.

**Step 1 — Nominal bin identification**

    k₀ = round(f_nom · N / fs)          (nearest DFT bin to nominal frequency)

Evaluate Goertzel filters at bins k₀-1, k₀, k₀+1.

**Step 2 — Goertzel recursion (per bin k)**

The standard Goertzel second-order recursion for a block of N samples:

    coeff = 2 cos(2π k / N)
    s[0] = s[-1] = 0
    for n = 0 … N-1:
        s_new = x[n] + coeff · s[n] - s[n-1]
    Y[k] = s[N-1] - exp(-j2πk/N) · s[N-2]

This gives the complex DFT coefficient X[k] using only real arithmetic
inside the loop; the complex conversion happens once at the end.

Real-valued output (sufficient for magnitude spectrum):

    |Y[k]|² = s[N-1]² + s[N-2]² - coeff · s[N-1] · s[N-2]

**Step 3 — Jacobsen interpolation**

Given X[k₀-1], X[k₀], X[k₀+1] (complex), the Jacobsen estimator [1]:

    δ = -Re{(X[k₀+1] - X[k₀-1]) / (2 X[k₀] - X[k₀-1] - X[k₀+1])}
    f̂ = (k₀ + δ) · fs / N

For a rectangular window this is unbiased for pure tones; the Hann window
version replaces the denominator as described in [2].

**Block latency**

Each estimate is produced after a complete N-sample block.  Between blocks,
the previous estimate is held (zero-order hold, fully causal).

References
----------
.. [1] Jacobsen, E., & Kootsookos, P. (2007). "Fast, accurate frequency
       estimators." *IEEE Signal Processing Magazine*, 24(3), 123-125.
       DOI: 10.1109/MSP.2007.361611

.. [2] Jacobsen, E., & Lyons, R. (2003). "The sliding DFT." *IEEE Signal
       Processing Magazine*, 20(2), 74-80. DOI: 10.1109/MSP.2003.1184347

.. [3] Goertzel, G. (1958). "An algorithm for the evaluation of finite
       trigonometric series." *The American Mathematical Monthly*, 65(1),
       34-35. DOI: 10.2307/2310304

.. [4] Sysel, P., & Rajmic, P. (2012). "Goertzel algorithm generalised to
       non-integer multiples of fundamental frequency." *EURASIP Journal on
       Advances in Signal Processing*, 2012(1), 56.
       DOI: 10.1186/1687-6180-2012-56

.. [5] Grandke, T. (1983). "Interpolation algorithms for discrete Fourier
       transforms of weighted signals." *IEEE Trans. Instrumentation and
       Measurement*, 32(2), 350-355. DOI: 10.1109/TIM.1983.4315077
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


class GoertzelEstimator(BaseEstimator):
    """
    Goertzel DFT frequency estimator with Jacobsen sub-bin interpolation.

    Evaluates three DFT bins (k₀-1, k₀, k₀+1) per N-sample block using
    the Goertzel second-order IIR recursion, then applies Jacobsen's
    interpolation formula to achieve sub-bin resolution.

    Complexity: O(N) per block (3 Goertzel filters in parallel).
    Latency:    ``window_size - 1`` samples (one block before first output).
    """

    SPEC = EstimatorSpec(
        name="Goertzel",
        family="Window",
        family_path="monophasic/f2_window",
        complexity="O(N)",
        latency_type="block",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
        is_three_phase=False,
    )

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "window_size": 512}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[256, 512, 1024, 2048],
                    description=(
                        "DFT block length N (samples). "
                        "Larger → finer bin spacing fs/N, higher latency. "
                        "At fs=10 kHz: N=512→19.5 Hz/bin, N=1024→9.8 Hz/bin."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self.NOMINAL_FREQ_HZ = nominal_frequency(self._config, self.SPEC)
        self._fs: float = float(self._config.get("fs", 10_000.0))
        self._N: int = max(16, int(self._config.get("window_size", 512)))
        self._buf: deque[float] = deque(maxlen=self._N)
        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._block_cnt: int = 0

        # Nominal bin and Goertzel coefficients for k₀-1, k₀, k₀+1
        k0 = round(self.NOMINAL_FREQ_HZ * self._N / self._fs)
        k0 = max(1, min(k0, self._N // 2 - 2))  # keep in safe range
        self._k0: int = k0
        self._bins: tuple[int, int, int] = (k0 - 1, k0, k0 + 1)
        self._coeffs: tuple[float, ...] = tuple(
            2.0 * math.cos(2.0 * math.pi * k / self._N) for k in self._bins
        )

    def structural_latency_samples(self) -> int:
        return self._N - 1

    # ── Public interface ───────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        """Per-sample stub: accumulate into block buffer, emit on full block."""
        self._buf.append(float(np.atleast_1d(voltage)[0]))
        self._block_cnt += 1

        if len(self._buf) < self._N:
            return EstimatorOutput(frequency_hz=self._f_est, valid=False)

        if self._block_cnt >= self._N:
            self._block_cnt = 0
            block = np.array(self._buf, dtype=float)
            self._f_est = self._estimate_block(block)

        return EstimatorOutput(
            frequency_hz=self._f_est,
            valid=self._block_cnt == 0,
        )

    def run(self, v_array: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        """Batch: non-overlapping blocks, zero-order hold between blocks."""
        self.reset()
        v = np.asarray(v_array, dtype=float)
        n_total = len(v)
        out = np.full(n_total, self.NOMINAL_FREQ_HZ, dtype=float)

        ends: list[int] = []
        freqs: list[float] = []

        for start in range(0, n_total - self._N + 1, self._N):
            block = v[start : start + self._N]
            freqs.append(self._estimate_block(block))
            ends.append(start + self._N - 1)

        for j, end_idx in enumerate(ends):
            next_end = ends[j + 1] if j + 1 < len(ends) else n_total
            out[end_idx:next_end] = freqs[j]

        return out

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self._f_est

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _estimate_block(self, block: np.ndarray[Any, Any]) -> float:
        """Goertzel + Jacobsen interpolation on one N-sample block."""
        X = [
            self._goertzel_complex(block, k, c)
            for k, c in zip(self._bins, self._coeffs)
        ]

        f_hat = self._jacobsen_interpolate(X[0], X[1], X[2])
        if not (self.MIN_VALID_FREQ_HZ < f_hat < self.MAX_VALID_FREQ_HZ):
            return self.NOMINAL_FREQ_HZ
        return f_hat

    def _goertzel_complex(
        self,
        x: np.ndarray[Any, Any],
        k: int,
        coeff: float,
    ) -> complex:
        """
        Evaluate DFT bin k for block x using the Goertzel second-order recursion.

        Returns: X[k] = s[N-1] - exp(-j2πk/N) · s[N-2]

        Parameters
        ----------
        x : ndarray, shape (N,)
        k : int — DFT bin index
        coeff : float — 2 cos(2πk/N), precomputed
        """
        s1 = 0.0  # s[n-1]
        s2 = 0.0  # s[n-2]
        for sample in x:
            s0 = float(sample) + coeff * s1 - s2
            s2 = s1
            s1 = s0

        # Complex DFT coefficient X[k] = s[N-1]·e^{j2πk/N} - s[N-2]
        # Derivation: the extra Goertzel step with x[N]=0 gives
        #   y[N] = 2cos·s[N-1] - s[N-2]
        # then X[k] = y[N] - e^{-j2πk/N}·s[N-1]
        #           = s[N-1]·e^{+j2πk/N} - s[N-2]      (simplified form)
        omega_k = 2.0 * math.pi * k / self._N
        real_part = s1 * math.cos(omega_k) - s2
        imag_part = s1 * math.sin(omega_k)
        return complex(real_part, imag_part)

    def _jacobsen_interpolate(self, Xm1: complex, X0: complex, Xp1: complex) -> float:
        """
        Jacobsen sub-bin interpolation [1].

            δ = -Re{(X[k+1] - X[k-1]) / (2 X[k] - X[k-1] - X[k+1])}
            f̂ = (k₀ + δ) · fs / N
        """
        numer = Xp1 - Xm1
        denom = 2.0 * X0 - Xm1 - Xp1

        if abs(denom) < 1e-30:
            return self.NOMINAL_FREQ_HZ

        delta = -float((numer / denom).real)
        delta = float(np.clip(delta, -1.0, 1.0))  # physical bound: ±1 bin
        return (self._k0 + delta) * self._fs / self._N
