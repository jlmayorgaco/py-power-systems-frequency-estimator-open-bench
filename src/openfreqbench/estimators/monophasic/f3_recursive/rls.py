"""
estimators/monophasic/f3_recursive/rls.py

Recursive Least Squares (RLS) AR(2) Frequency Estimator
========================================================

Algorithm
---------
Models the power-system voltage as a stationary sinusoid satisfying an
AR(2) difference equation:

    y[n] = a₁ · y[n-1] + a₂ · y[n-2] + ε[n]

For a noiseless sinusoid at angular frequency ω = 2πf:

    a₁ = 2 cos(ω Tₑ),   a₂ = -1

where Tₑ = decim / fs is the effective sampling period after optional
downsampling by an integer factor ``decim``.

A standard matrix RLS recursion (forgetting factor λ) estimates [a₁, a₂]
from successive input pairs:

    φ[n] = [y[n-1], y[n-2]]  (before storing y[n])
    s = ||φ[n]||₂ + 1e-12, u = φ[n] / s, d = y[n] / s
    K[n] = P[n-1] u / (λ + uᵀ P[n-1] u)
    θ[n] = θ[n-1] + K[n] (d - uᵀ θ[n-1])
    A = I - K[n] uᵀ
    P[n] = A P[n-1] Aᵀ / λ + K[n] K[n]ᵀ  (joseph-v1)

The historical legacy-v1 covariance omits the final outer product.

Frequency is recovered from â₁:

    f̂ = acos(â₁ / 2) / (2π Tₑ)

A short moving-average post-filter on length ``win_smooth`` reduces
estimation noise.

Decimation note
---------------
Downsampling by ``decim`` before RLS update reduces computational load and
extends the effective window without extra memory.  The nominal decimated
period must satisfy Tₑ < 1 / (2 f_max) to avoid aliasing.

Regression-vector convention
-----------------------------
The regression vector φ is formed from the **two most-recently processed
(decimated) samples that precede the current observation**.  It is captured
*before* the new observation is stored, so it never includes the current
sample — this is the key causal correctness requirement.

References
----------
.. [1] Haykin, S. (2002). *Adaptive Filter Theory* (4th ed.).
       Prentice Hall. Chapter 9 (RLS algorithm).

.. [2] Kay, S. M. (1988). *Modern Spectral Estimation: Theory and
       Application*. Prentice Hall. Section 7.5 (AR frequency estimation).

.. [3] Proakis, J. G., & Manolakis, D. G. (2007). *Digital Signal
       Processing* (4th ed.). Pearson. Section 14.5.

.. [4] Sidhu, T. S., Sachdev, M. S., & Wood, H. C. (1995). "Detection and
       classification of power system faults using DSP techniques."
       *IEEE Trans. Power Delivery*, 10(3), 1585-1591.

.. [5] Dash, P. K., Pradhan, A. K., & Panda, G. (1999). "Frequency
       estimation of distorted power systems signals using extended complex
       Kalman filter." *IEEE Trans. Power Delivery*, 14(3), 761-767.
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


class RLSEstimator(BaseEstimator):
    """
    RLS AR(2) frequency estimator with optional decimation and MA post-filter.

    Complexity: O(1) per decimated sample (4-element matrix algebra).
    Latency:    ``(win_smooth + startup_lags) * decim`` samples through first valid output.

    Warning: start-up error of the default configuration (#342). Measured on
    synthetic 60 Hz tones at 10 kHz and 50 dB, with no event, for start
    phases 15 degrees apart. The error stayed above 0.5 Hz for 0.16 to 0.43 s
    when the record started at a zero crossing and for 2.17 to 7.85 s at the
    other phases. Every sample from index 999 on was marked valid. The
    default ``warm_up_s = 0.10`` of the frequency metrics removes only the
    first 1000 samples and does not exclude this error.

    In the window 300 to 800 ms after the start, the median q99 error was
    6.98 to 20.0 Hz when the record started at least 30 degrees from a zero
    crossing and 0.49 to 3.79 Hz within 15 degrees. The output is limited to
    40-80 Hz, so 20 Hz is the largest error possible there. The lower values
    hold only for ``decim = 50``: from a zero crossing, the median was 7.1 to
    8.4 Hz with ``decim = 10`` and 19.3 to 19.4 Hz with ``decim = 100``.

    In the same window ``measured-v1`` alone left at most 0.14 Hz.
    ``joseph-v1`` alone still reached 20 Hz at two start phases. With both,
    q99 was at most 0.0095 Hz.
    Evidence and limits: docs/next/PUNTO342.md.

    Parameters
    ----------
    fs : float
        Sampling rate (Hz).  Default 10 000 Hz.
    lam : float
        Forgetting factor λ ∈ (0, 1].  Larger → more noise averaging;
        smaller → faster tracking.  Default 0.99.
    win_smooth : int
        Length of the MA post-filter on frequency estimates.  Default 20.
    decim : int
        Decimation factor (process every ``decim``-th sample).  Default 50.
        Effective sample rate = fs / decim.
    startup_policy : str
        "padded-v1" (historical default) fits from the first decimated sample.
        "measured-v1" collects two real lags before fitting. The prior ages
        on both ticks, and the smoother only counts actual fits.
    covariance_policy : str
        "legacy-v1" preserves the original covariance update.
        "joseph-v1" includes the unit-weight observation term after
        normalization and checks that the covariance stays positive definite.
    """

    SPEC = EstimatorSpec(
        name="RLS",
        family="Recursive",
        family_path="monophasic/f3_recursive",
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
            "lam": 0.99,
            "win_smooth": 20,
            "decim": 50,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="lam",
                    default=0.99,
                    type="float",
                    values=[0.98, 0.99, 0.995, 0.999],
                    description=(
                        "Forgetting factor λ.  Larger → more noise averaging; "
                        "smaller → faster transient tracking."
                    ),
                ),
                TuningParam(
                    name="win_smooth",
                    default=20,
                    type="int",
                    values=[5, 10, 20, 50],
                    description="MA post-filter length for frequency smoothing.",
                ),
                TuningParam(
                    name="decim",
                    default=50,
                    type="int",
                    values=[10, 20, 50, 100],
                    description=(
                        "Decimation factor before RLS update.  "
                        "Effective rate = fs / decim."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self._apply_nominal()
        fs: float = float(self._config.get("fs", 10_000.0))
        self._lam: float = float(self._config.get("lam", 0.99))
        self._decim: int = max(1, int(self._config.get("decim", 50)))
        self._smooth_win: int = max(1, int(self._config.get("win_smooth", 20)))

        startup = self._config.get("startup_policy", "padded-v1")
        if startup not in ("padded-v1", "measured-v1"):
            raise ValueError("Unknown RLS startup_policy")
        self._startup_lags = 2 if startup == "measured-v1" else 0
        covariance = self._config.get("covariance_policy", "legacy-v1")
        if covariance not in ("legacy-v1", "joseph-v1"):
            raise ValueError("Unknown RLS covariance_policy")
        self._joseph = covariance == "joseph-v1"
        self._strict_rls = bool(self._startup_lags or self._joseph)
        if self._strict_rls:
            if not 0.0 < self._lam <= 1.0:
                raise ValueError("RLS requires 0 < lam <= 1")
            if not math.isfinite(fs) or fs <= 0:
                raise ValueError("RLS requires a finite positive sampling rate")
        self._dt_eff: float = self._decim / fs

        # AR(2) initialisation at nominal frequency
        w0 = 2.0 * math.pi * self.NOMINAL_FREQ_HZ
        a1_init = 2.0 * math.cos(w0 * self._dt_eff)
        # theta = [a₁, a₂]; a₂ initialised to -1 (ideal sinusoid value)
        self._theta: np.ndarray[Any, Any] = np.array([a1_init, -1.0], dtype=float)

        # RLS covariance matrix — large initial value → fast initial adaptation
        self._P: np.ndarray[Any, Any] = np.eye(2, dtype=float) * 100.0

        # Shift register for the two most recent *decimated* observations
        # (maxlen=3 so after appending y[n] we can still retrieve y[n-1] and y[n-2])
        self._y_sr: deque[float] = deque(
            [] if self._startup_lags else [0.0] * 3,
            maxlen=3,
        )

        self._decim_cnt: int = 0
        self._f_buf: deque[float] = deque(maxlen=self._smooth_win)
        self._last_f: float = self.NOMINAL_FREQ_HZ

    def structural_latency_samples(self) -> int:
        return (self._smooth_win + self._startup_lags) * self._decim

    # ── Public interface ───────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        z = float(np.atleast_1d(voltage)[0])

        if self._strict_rls and not math.isfinite(z):
            raise ValueError("RLS requires finite voltage samples")

        # Decimation gate: only update the RLS filter every `_decim` samples
        if self._decim_cnt + 1 < self._decim:
            self._decim_cnt += 1
            return EstimatorOutput(
                frequency_hz=self._last_f,
                valid=len(self._f_buf) >= self._smooth_win,
            )
        if self._joseph:
            self._check_covariance(self._P)
        if len(self._y_sr) < self._startup_lags:
            # Advance the forgetting clock without inventing a lag or a fit.
            aged = self._P / self._lam
            self._check_covariance(aged)
            self._P = aged
            self._y_sr.append(z)
            self._decim_cnt = 0
            return EstimatorOutput(frequency_hz=self._last_f, valid=False)

        if not self._strict_rls:
            # Preserve the historical tick even when a legacy fit raises.
            self._decim_cnt = 0
        self._rls_step(z)
        self._decim_cnt = 0

        return EstimatorOutput(
            frequency_hz=self._last_f,
            valid=len(self._f_buf) >= self._smooth_win,
        )

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self.update(v_sample).frequency_hz

    # ── Internal algorithm ────────────────────────────────────────────────────

    @staticmethod
    def _check_covariance(cov: np.ndarray[Any, Any]) -> None:
        if not np.isfinite(cov).all() or cov[0, 1] != cov[1, 0]:
            raise FloatingPointError("Invalid RLS covariance")
        # Sylvester's criterion for this symmetric 2x2 matrix. Scaling
        # avoids overflow and rejects numerically singular positive diagonals.
        a, b, c = float(cov[0, 0]), float(cov[0, 1]), float(cov[1, 1])
        scale = max(a, abs(b), c)
        if a <= 0 or c <= 0 or (a / scale) * (c / scale) <= (b / scale) ** 2:
            raise FloatingPointError("RLS covariance lost positive definiteness")

    def _rls_step(self, z: float) -> None:
        """One RLS update step on a single decimated observation *z*."""
        # Build φ = [y[n-1], y[n-2]] BEFORE storing y[n] = z.
        # _y_sr contains [..., y[n-2], y[n-1]] (newest at index -1, maxlen=3).
        phi = np.array([self._y_sr[-1], self._y_sr[-2]], dtype=float)

        # Normalise regression vector for numerical stability
        norm = float(np.linalg.norm(phi)) + 1e-12
        phi_n = phi / norm
        d = z / norm
        if self._strict_rls and not (math.isfinite(norm) and math.isfinite(d)):
            raise FloatingPointError("Nonfinite normalized RLS observation")

        # RLS innovation
        y_pred = float(self._theta @ phi_n)
        err = d - y_pred

        # Kalman-gain update
        Pphi = self._P @ phi_n
        denom = self._lam + float(phi_n @ Pphi)
        if self._strict_rls and (not math.isfinite(denom) or denom <= 0):
            raise FloatingPointError("Invalid normalized RLS gain")
        if not self._joseph:
            denom = max(denom, 1e-12)

        K = Pphi / denom
        theta = self._theta + K * err

        # Prediction covariance is P/lam. The observation contribution K Kᵀ
        # has unit weight in the normalized problem and is outside that division.
        IKphi = np.eye(2) - np.outer(K, phi_n)
        cov = (IKphi @ self._P @ IKphi.T) / self._lam
        if self._joseph:
            cov += np.outer(K, K)
        cov = 0.5 * (cov + cov.T)
        if self._strict_rls:
            if not np.isfinite(theta).all() or not np.isfinite(cov).all():
                raise FloatingPointError("Nonfinite RLS update")
            if self._joseph:
                self._check_covariance(cov)
        self._theta, self._P = theta, cov

        # Store current observation
        self._y_sr.append(z)

        # Recover frequency from â₁ = θ[0] ≈ 2 cos(ω Tₑ)
        a1 = float(np.clip(self._theta[0], -1.9999, 1.9999))
        arg = float(np.clip(a1 / 2.0, -1.0, 1.0))
        try:
            w = math.acos(arg) / self._dt_eff
            f_inst = w / (2.0 * math.pi)
        except ValueError:
            f_inst = self.NOMINAL_FREQ_HZ

        if not math.isfinite(f_inst):
            f_inst = self.NOMINAL_FREQ_HZ
        f_inst = float(np.clip(f_inst, self.MIN_VALID_FREQ_HZ, self.MAX_VALID_FREQ_HZ))

        self._f_buf.append(f_inst)
        if len(self._f_buf) >= self._smooth_win:
            self._last_f = float(np.mean(self._f_buf))
