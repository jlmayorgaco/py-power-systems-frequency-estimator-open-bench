"""
estimators/monophasic/f2_window/tft.py

Taylor-Fourier Transform (TFT) Frequency Estimator
====================================================

Algorithm
---------
The Taylor-Fourier Transform (TFT) generalises the DFT by modelling the
signal as a multi-harmonic Taylor-Fourier series within a short analysis
window [1, 2, 3]:

    x(t) ≈ Σ_{h=1}^{H} Σ_{m=0}^{K}
              τ^m · [A_{h,m} cos(h ω₀ t) + B_{h,m} sin(h ω₀ t)]

where τ = t - t_c (centred time), ω₀ = 2π f_nom, H is the number of
harmonics, and K is the Taylor order.

The design matrix Φ ∈ R^{N * 2HK+2H} has columns:

    Φ_{n, 2((h-1)(K+1)+m)}   = τ_n^m cos(h ω₀ t_n)
    Φ_{n, 2((h-1)(K+1)+m)+1} = τ_n^m sin(h ω₀ t_n)

Hann-weighted WLS (identical to the DynamicPhasor estimator but
multi-harmonic) yields coefficient vector θ.  The fundamental phasor
and its derivative are extracted from the h=1 block of θ:

    X₀ = A_{1,0} - j B_{1,0}       (complex phasor, m=0 of h=1)
    Ẋ₀ = A_{1,1} - j B_{1,1}       (phasor derivative, m=1 of h=1)

Frequency and ROCOF identical to the DynamicPhasor case:

    f̂    = f₀ + Im(Ẋ₀ · X₀*) / (2π |X₀|²)
    df/dt = (1/2π) · Im(Ẍ₀/X₀ - (Ẋ₀/X₀)²)  [if K ≥ 2]

Differences from DynamicPhasor
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
* **Multi-harmonic**: including harmonic columns in Φ removes their
  contribution from the fundamental estimate, reducing harmonic interference
  bias.  With H=1 the TFT is mathematically identical to DynamicPhasor.
* **Hann window**: Hann weights are mandatory (reduce spectral leakage from
  off-harmonic content) — they are also used in DynamicPhasor.
* **Latency semantics**: ``latency_type = "causal"`` here because
  ``run()`` emits results at the last sample of each window (not the centre),
  making the estimator strictly causal at the cost of half-window additional
  latency compared to the centred interpretation.

Precomputation strategy
~~~~~~~~~~~~~~~~~~~~~~~
The Hann-weighted pseudo-inverse Φ† = (ΦᵀWΦ)⁻¹ΦᵀW is precomputed at
``reset()`` for the fixed window geometry.  Per-frame cost is one
matrix-vector multiply O(N · 2H(K+1)).

For H harmonics and Taylor order K with window N = 512:
    H=1, K=2: Φ ∈ R^{512*6},  Φ†: 6*512 → very fast
    H=3, K=2: Φ ∈ R^{512*18}, Φ†: 18*512 → still fast

References
----------
.. [1] de la O. Serna, J. A. (2011). "Synchrophasor measurement with
       polynomial phase-locked-loop Taylor-Fourier filters." *IEEE Trans.
       Instrumentation and Measurement*, 64(2), 328-337.
       DOI: 10.1109/TIM.2014.2344132

.. [2] Platas-Garza, M. A., & de la O. Serna, J. A. (2010). "Polynomial
       implementation of the Taylor-Fourier transform for harmonic analysis."
       *IEEE Trans. Instrumentation and Measurement*, 63(12), 2846-2854.
       DOI: 10.1109/TIM.2014.2340993

.. [3] de la O. Serna, J. A. (2007). "Dynamic phasor estimates for power
       system oscillations." *IEEE Trans. Instrumentation and Measurement*,
       56(5), 1648-1657. DOI: 10.1109/TIM.2007.904546

.. [4] Bertocco, M., Frigo, G., Narduzzi, C., Muscas, C., & Pegoraro, P. A.
       (2014). "Compressive sensing for the Taylor-Fourier model in synchro-
       phasor estimation." *IEEE Trans. Instrumentation and Measurement*,
       63(12), 2824-2836. DOI: 10.1109/TIM.2014.2318521

.. [5] IEEE Std C37.118.1-2011. *IEEE Standard for Synchrophasor Measurements
       for Power Systems*. IEEE Power & Energy Society.

.. [6] Narduzzi, C., Bertocco, M., Frigo, G., & Giorgi, G. (2018).
       "Fast-TFT: an accurate and computationally efficient algorithm for
       synchrophasor measurement." *IEEE Trans. Instrumentation and
       Measurement*, 67(6), 1331-1343. DOI: 10.1109/TIM.2017.2779378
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

_MIN_AMP_SQ = 1e-20


class TFTEstimator(BaseEstimator):
    """
    Taylor-Fourier Transform (TFT) synchrophasor frequency estimator.

    Multi-harmonic (H harmonics, Taylor order K) window-based estimator.
    The harmonic columns decorrelate the fundamental frequency estimate from
    harmonic interference; higher Taylor order captures linear FM and ROCOF.

    Complexity: O(N · H · K) per frame (Φ† precomputed at reset).
    Latency:    ``window_size - 1`` samples (causal; estimate placed at
                last sample of each window).

    Parameters
    ----------
    fs : float
        Sampling rate (Hz).  Default 10 000 Hz.
    window_size : int
        Analysis window N (samples).  Default 512.
    taylor_order : int
        Taylor polynomial order K ∈ {1, 2, 3}.  K=1 gives frequency only;
        K=2 adds ROCOF.  Default 2.
    n_harmonics : int
        Number of harmonics H ≥ 1.  Including harmonics reduces bias from
        harmonic interference on the fundamental estimate.  Default 3.
    """

    SPEC = EstimatorSpec(
        name="TFT",
        family="Spectral",
        family_path="monophasic/f2_window",
        complexity="O(N²)",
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
            "window_size": 512,
            "taylor_order": 2,
            "n_harmonics": 3,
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
                    description="Analysis window length N (samples).",
                ),
                TuningParam(
                    name="taylor_order",
                    default=2,
                    type="int",
                    values=[1, 2, 3],
                    description=(
                        "Taylor polynomial order K.  K=1 → frequency; "
                        "K=2 → frequency + ROCOF."
                    ),
                ),
                TuningParam(
                    name="n_harmonics",
                    default=3,
                    type="int",
                    values=[1, 2, 3, 5],
                    description=(
                        "Number of harmonics modelled.  Higher H → less "
                        "harmonic-interference bias on fundamental frequency."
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
        self._K: int = max(1, min(3, int(self._config.get("taylor_order", 2))))
        self._H: int = max(1, int(self._config.get("n_harmonics", 3)))

        self._f_est: float = self._nominal
        self._rocof_est: float = float("nan")
        self._amp_est: float = float("nan")

        # Precompute multi-harmonic WLS pseudo-inverse
        self._Phi_pinv = self._build_pinv()

        # Sliding buffer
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
        """Batch: 50 % overlap sliding-window TFT."""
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

    def _build_pinv(self) -> np.ndarray[Any, Any]:
        """
        Precompute Hann-weighted WLS pseudo-inverse for the multi-harmonic
        Taylor-Fourier basis.

        Column ordering:
            For h = 1 … H, m = 0 … K:
                col 2*((h-1)*(K+1)+m)  : τ^m · cos(h ω₀ t)
                col 2*((h-1)*(K+1)+m)+1: τ^m · sin(h ω₀ t)

        Fundamental-frequency coefficients are at indices 0..2K+1 (h=1 block).
        """
        N = self._N
        K = self._K
        H = self._H
        fs = self._fs
        omega0 = 2.0 * np.pi * self._nominal

        t = np.arange(N) / fs
        t_c = (N - 1) / (2.0 * fs)
        tau = t - t_c  # centred time

        w = np.hanning(N)  # Hann window weights

        cols = []
        for h in range(1, H + 1):
            cos_h = np.cos(h * omega0 * t)
            sin_h = np.sin(h * omega0 * t)
            for m in range(K + 1):
                tau_m = tau**m
                cols.append(tau_m * cos_h)
                cols.append(tau_m * sin_h)

        Phi = np.column_stack(cols)  # (N, 2*H*(K+1))

        PhiTW = (Phi * w[:, None]).T  # (2H(K+1), N)
        PhiTWPhi = PhiTW @ Phi

        try:
            Phi_pinv = np.linalg.solve(PhiTWPhi, PhiTW)
        except np.linalg.LinAlgError:
            Phi_pinv = np.linalg.lstsq(PhiTWPhi, PhiTW, rcond=None)[0]

        return Phi_pinv  # (2H(K+1), N)

    def _process_frame(self, frame: np.ndarray[Any, Any]) -> None:
        """
        Solve TFT WLS on one frame and update _f_est, _rocof_est, _amp_est.

        The coefficient vector θ is arranged as:
            h=1: [A_{1,0}, B_{1,0}, A_{1,1}, B_{1,1}, …, A_{1,K}, B_{1,K}]
            h=2: …
        Indices 0..2K+1 correspond to the fundamental (h=1).
        """
        self._frame_valid = False
        self._rocof_est = float("nan")
        self._amp_est = float("nan")
        theta = self._Phi_pinv @ frame

        # Fundamental phasor zeroth-order coefficients (h=1, m=0)
        A0 = float(theta[0])
        B0 = float(theta[1])
        amp_sq = A0 * A0 + B0 * B0

        if not np.isfinite(amp_sq) or amp_sq < _MIN_AMP_SQ:
            return

        self._amp_est = float(np.sqrt(amp_sq))

        # First-order phasor derivative (h=1, m=1), present when K≥1
        if self._K >= 1:
            A1 = float(theta[2])
            B1 = float(theta[3])
            # Cosine phasor: Im(Ż·Z*/|Z|²)/(2π) = (B₀A₁-A₀B₁)/(2π|X₀|²)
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
