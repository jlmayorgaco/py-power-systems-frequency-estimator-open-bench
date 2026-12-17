"""
estimators/monophasic/f2_window/dynamic_phasor.py

Dynamic Phasor Estimator (Taylor-Fourier, Single Fundamental)
==============================================================

Algorithm
---------
The *dynamic phasor* model represents a power-system signal as a slowly
time-varying complex amplitude (phasor) whose Taylor expansion within a
short analysis window yields the instantaneous frequency and ROCOF [1, 2]:

    x(t) ≈ Re{ X(t) · exp(j ω₀ t) }

    X(t) ≈ Σ_{m=0}^{K} (X⁽ᵐ⁾ / m!) · τᵐ

where τ = t - t_c is time relative to the window centre t_c, ω₀ = 2π f_nom,
and X⁽ᵐ⁾ is the m-th complex Taylor coefficient.

Expanding into real components:

    x(t_n) ≈ Σ_{m=0}^{K} τ_n^m · [A_m cos(ω₀ t_n) + B_m sin(ω₀ t_n)]

with τ_n = (n - (N-1)/2) / fs (centred, in seconds).

The (2K+2) real unknowns θ = [A₀, B₀, A₁, B₁, …, A_K, B_K] are found by
Hann-weighted least squares on each N-sample frame:

    Φ ∈ R^{N * 2(K+1)},
    Φ_{n, 2m}   = τ_n^m cos(ω₀ t_n)
    Φ_{n, 2m+1} = τ_n^m sin(ω₀ t_n)

    θ* = argmin ‖W^{½}(y - Φθ)‖²  =  (Φᵀ W Φ)⁻¹ Φᵀ W y

where W = diag(w) with w the length-N Hann window.

Frequency estimation
~~~~~~~~~~~~~~~~~~~~
From the zeroth- and first-order coefficients at the window centre (τ = 0):

    X₀ = A₀ - j B₀   (complex phasor amplitude)
    Ẋ₀ = A₁ - j B₁   (phasor time derivative)

Instantaneous frequency:

    f̂ = f₀ + Im(Ẋ₀ · X₀*) / (2π |X₀|²)
       = f₀ + (B₀ A₁ - A₀ B₁) / (2π (A₀² + B₀²))

ROCOF from the second-order coefficient (if K ≥ 2):

    Ẍ₀ = 2(A₂ - j B₂)
    df/dt = (1/2π) · Im(Ẍ₀/X₀ - (Ẋ₀/X₀)²)   [Hz/s]

Precomputation
~~~~~~~~~~~~~~
The Hann-weighted pseudo-inverse Φ† = (ΦᵀWΦ)⁻¹ ΦᵀW depends only on N, K,
f_nom, and fs — all fixed at construction time.  It is computed once in
``reset()`` and reused for every frame via a simple matrix-vector product
O(N · 2(K+1)), irrespective of the window start position (shift-invariance
of the centred time axis τ).

References
----------
.. [1] de la O. Serna, J. A. (2007). "Dynamic phasor estimates for power
       system oscillations." *IEEE Trans. Instrumentation and Measurement*,
       56(5), 1648-1657. DOI: 10.1109/TIM.2007.904546

.. [2] Platas-Garza, M. A., & de la O. Serna, J. A. (2011). "Dynamic phasor
       and frequency estimates through the discrete Taylor-Fourier transform."
       *IEEE Trans. Instrumentation and Measurement*, 60(5), 1614-1622.
       DOI: 10.1109/TIM.2010.2085270

.. [3] de la O. Serna, J. A., & Rodriguez-Maldonado, J. (2012). "Instantaneous
       oscillating phasor estimates with Taylor K-Gibbs filters." *IEEE Trans.
       Power Systems*, 26(4), 2336-2344. DOI: 10.1109/TPWRS.2011.2138745

.. [4] Bertocco, M., Frigo, G., Narduzzi, C., Muscas, C., & Pegoraro, P. A.
       (2014). "Compressive sensing for the Taylor-Fourier model in synchro-
       phasor estimation." *IEEE Trans. Instrumentation and Measurement*,
       63(12), 2824-2836. DOI: 10.1109/TIM.2014.2318521

.. [5] IEEE Std C37.118.1-2011. *IEEE Standard for Synchrophasor Measurements
       for Power Systems*. IEEE Power & Energy Society.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)

_MIN_AMP_SQ = 1e-20  # guard against division by near-zero amplitude


class DynamicPhasorEstimator(BaseEstimator):
    """
    Dynamic Phasor (Taylor-Fourier) frequency estimator.

    Fits a K-th order Taylor expansion of the fundamental phasor to each
    Hann-weighted N-sample frame via weighted least squares.  Frequency is
    extracted from the ratio of the first- to zeroth-order coefficients.

    Complexity: O(N · K) per frame (pseudo-inverse precomputed at reset).
    Latency:    ``window_size - 1`` samples (one complete frame required).

    Parameters
    ----------
    fs : float
        Sampling rate (Hz).  Default 10 000 Hz.
    window_size : int
        Analysis window length N (samples).  Default 512.
    taylor_order : int
        Taylor expansion order K ∈ {0, 1, 2, 3}.  K=0 is a static phasor
        (no frequency tracking beyond the nominal).  K=1 gives instantaneous
        frequency.  K=2 additionally provides ROCOF.  Default 2.
    """

    SPEC = EstimatorSpec(
        name="DynamicPhasor",
        family="Window",
        family_path="monophasic/f2_window",
        complexity="O(N·K)",
        latency_type="block",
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
            "window_size": 512,
            "taylor_order": 2,
        }

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=512,
                    type="int",
                    values=[128, 256, 512, 1024],
                    description=(
                        "Analysis window length N.  Larger → lower bias on "
                        "slowly varying signals; smaller → faster transient response."
                    ),
                ),
                TuningParam(
                    name="taylor_order",
                    default=2,
                    type="int",
                    values=[0, 1, 2, 3],
                    description=(
                        "Taylor polynomial order K for the phasor envelope.  "
                        "K=1 gives instantaneous frequency; K=2 adds ROCOF."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self._nominal = float(self._config["nominal_hz"])
        if not self.MIN_VALID_FREQ_HZ < self._nominal < self.MAX_VALID_FREQ_HZ:
            raise ValueError("Nominal frequency outside the supported range")
        self._fs: float = float(self._config.get("fs", 10_000.0))
        self._N: int = max(8, int(self._config.get("window_size", 512)))
        self._K: int = max(0, min(3, int(self._config.get("taylor_order", 2))))

        self._f_est: float = self._nominal
        self._rocof_est: float = float("nan")
        self._amp_est: float = float("nan")

        # Precompute Hann-weighted pseudo-inverse
        self._Phi_pinv, self._tau = self._build_pinv()

        # Ring buffer for incoming samples
        self._buf: np.ndarray[Any, Any] = np.zeros(self._N)
        self._fill: int = 0
        self._frame_valid = False
        self._hop: int = max(1, self._N // 2)

    def structural_latency_samples(self) -> int:
        return self._N - 1

    # ── Public interface ───────────────────────────────────────────────────────

    def update(
        self,
        voltage: float | np.ndarray[Any, Any],
        timestamp: float = 0.0,
    ) -> EstimatorOutput:
        """Hold the last completed frame and shift the overlap just once per hop."""
        self._buf[self._fill] = (
            float(voltage.flat[0]) if isinstance(voltage, np.ndarray) else voltage
        )
        self._fill += 1
        if self._fill == self._N:
            self._process_frame(self._buf)
            self._fill -= self._hop
            self._buf[: self._fill] = self._buf[self._hop :]

        return EstimatorOutput(
            frequency_hz=self._f_est,
            valid=self._frame_valid,
            rocof_hz_s=self._rocof_est,
            amplitude_pu=self._amp_est,
        )

    def run(self, v_array: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        """Batch: 50 % overlap sliding-window dynamic phasor."""
        self.reset()
        v = np.asarray(v_array, dtype=float)
        n_total = len(v)
        out = np.full(n_total, self._nominal, dtype=float)

        hop = max(1, self._N // 2)

        ends: list[int] = []
        freqs: list[float] = []

        for start in range(0, n_total - self._N + 1, hop):
            frame = v[start : start + self._N]
            self._process_frame(frame)
            ends.append(start + self._N - 1)
            freqs.append(self._f_est if self._frame_valid else float("nan"))

        for j, end_idx in enumerate(ends):
            next_end = ends[j + 1] if j + 1 < len(ends) else n_total
            out[end_idx:next_end] = freqs[j]

        return out

    def _step(self, v_sample: float | np.ndarray[Any, Any]) -> float:
        return self._f_est

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _build_pinv(self) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
        """
        Precompute the Hann-weighted WLS pseudo-inverse Φ† ∈ R^{2(K+1) * N}.

        Basis columns:
            Φ[:, 2m]   = τ^m · cos(ω₀ · t)
            Φ[:, 2m+1] = τ^m · sin(ω₀ · t)

        where t = n/fs (absolute), τ = t - t_c (centred on window midpoint).
        """
        N = self._N
        K = self._K
        fs = self._fs
        omega0 = 2.0 * np.pi * self._nominal

        t = np.arange(N) / fs  # absolute time
        t_c = (N - 1) / (2.0 * fs)  # window centre
        tau = t - t_c  # centred time

        # Hann window weights
        w = np.hanning(N)

        # Design matrix Φ ∈ R^{N * 2(K+1)}
        cols = []
        for m in range(K + 1):
            tau_m = tau**m
            cols.append(tau_m * np.cos(omega0 * t))
            cols.append(tau_m * np.sin(omega0 * t))
        Phi = np.column_stack(cols)  # (N, 2K+2)

        # Weighted pseudo-inverse via normal equations: (ΦᵀWΦ)⁻¹ ΦᵀW
        PhiTW = (Phi * w[:, None]).T  # (2K+2, N)
        PhiTWPhi = PhiTW @ Phi  # (2K+2, 2K+2)

        try:
            Phi_pinv = np.linalg.solve(PhiTWPhi, PhiTW)  # (2K+2, N)
        except np.linalg.LinAlgError:
            Phi_pinv = np.linalg.lstsq(PhiTWPhi, PhiTW, rcond=None)[0]

        return Phi_pinv, tau

    def _process_frame(self, frame: np.ndarray[Any, Any]) -> None:
        """Solve WLS on one frame and update _f_est, _rocof_est, _amp_est."""
        # θ = [A₀, B₀, A₁, B₁, ..., A_K, B_K]
        self._frame_valid = False
        self._rocof_est = float("nan")
        self._amp_est = float("nan")
        theta = self._Phi_pinv @ frame

        A0 = float(theta[0])
        B0 = float(theta[1])
        amp_sq = A0 * A0 + B0 * B0

        if not np.isfinite(amp_sq) or amp_sq < _MIN_AMP_SQ:
            # Near-zero amplitude: no reliable frequency estimate
            return

        self._amp_est = float(np.sqrt(amp_sq))

        if self._K >= 1:
            A1 = float(theta[2])
            B1 = float(theta[3])
            # Basis: col 2m = τᵐ cos(ω₀t), col 2m+1 = τᵐ sin(ω₀t)
            # Cosine phasor X = A - jB
            # Frequency: Im(Ż·Z*/|Z|²)/(2π) = (B₀A₁ - A₀B₁)/(2π|X₀|²)
            df = (B0 * A1 - A0 * B1) / (2.0 * np.pi * amp_sq)
            f_hat = self._nominal + df
        else:
            f_hat = self._nominal

        if not (self.MIN_VALID_FREQ_HZ < f_hat < self.MAX_VALID_FREQ_HZ):
            return

        self._f_est = float(f_hat)

        self._frame_valid = True
        if self._K >= 2:
            # Basis columns use tau**m without a factorial. X'' is 2 times
            # the quadratic coefficient. Phase acceleration is Im((log X)'').
            x = complex(A0, -B0)
            dx = complex(theta[2], -theta[3])
            ddx = 2 * complex(theta[4], -theta[5])
            self._rocof_est = (ddx / x - (dx / x) ** 2).imag / (2.0 * np.pi)
