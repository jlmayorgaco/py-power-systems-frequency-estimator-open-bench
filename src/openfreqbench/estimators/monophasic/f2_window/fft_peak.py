"""
estimators/monophasic/f2_window/fft_peak.py  [CANONICAL]

FFTPeakEstimator — Hann-windowed FFT with parabolic peak interpolation.

Algorithm
─────────
  1. Divide the signal into overlapping frames (window_size, 50% hop).
  2. Per frame:
       a. Apply a Hann window.
       b. Compute the one-sided DFT via rfft.
       c. Find the bin with maximum magnitude in [f_min, f_max].
       d. Refine the peak with a three-point parabolic fit to the linear
          magnitudes:
            alpha = |X[k-1]|,  β = |X[k]|,  gamma = |X[k+1]|
            δ = 0.5·(alpha - gamma) / (alpha - 2β + gamma)
            f̂ = (k + δ) · fs / N
  3. Each output sample holds the most recent completed frame's estimate
     (zero-order hold; fully causal).

Complexity:  O(N log N) per frame.
Latency:     window_size - 1 samples (fully causal).
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.estimators.common.validity import (
    frame_support,
    oscillates,
    requires_in_band,
)


class FFTPeakEstimator(BaseEstimator):
    """
    Hann-windowed FFT with three-point parabolic peak interpolation.

    Block-based: overrides ``run()`` for frame-level batch processing.
    ``update()`` returns the last frame's estimate (causal stub).

    The optional ``interpolation_policy`` selects the peak refinement.
    "parabolic-magnitude-v1" (default) keeps the historical parabola through
    three linear magnitudes. "hann-three-point-v1" inverts the main lobe of the
    Hann window. See ``_interpolate``.

    The optional ``validity_policy`` selects the mask of ``update()`` only, never
    the frequency. "legacy-v1" (default) keeps ``valid`` when the interpolated
    peak leaves the band and 60 Hz is delivered instead. "in-band-v1" withdraws
    validity until a later frame has its own in-band peak. "explained-refill-v2"
    also requires that one tone explains enough of the Hann-weighted frame, and a
    refilled frame after a dropout (#312).
    """

    SPEC = EstimatorSpec(
        name="FFTPeak",
        family="Spectral",
        family_path="monophasic/f2_window",
        complexity="O(N log N)",
        latency_type="causal",
        nominal_freq_hz=60.0,
        min_valid_freq_hz=40.0,
        max_valid_freq_hz=80.0,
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
                    values=[64, 128, 256, 512, 1024, 2048],
                    description=(
                        "FFT window length (samples). "
                        "Larger → finer frequency resolution but higher latency "
                        "and slower transient tracking. "
                        "At fs=10 kHz: 512→51.2 ms, 256→25.6 ms."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    def reset(self) -> None:
        self._window_size: int = int(self._config.get("window_size", 512))
        if self._window_size < 4:
            raise ValueError("FFTPeak requires at least four samples")
        policy = self._config.get("interpolation_policy", "parabolic-magnitude-v1")
        if policy not in ("parabolic-magnitude-v1", "hann-three-point-v1"):
            raise ValueError(f"Unknown FFTPeak interpolation_policy: {policy!r}")
        self._hann_inverse = policy == "hann-three-point-v1"
        self._requires_in_band = requires_in_band(self._config, "FFTPeak")
        self._refill = frame_support(self._config, self._window_size)
        self._frame_in_band = False
        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._samples: deque[float] = deque(maxlen=self._window_size)
        self._hann = np.hanning(self._window_size)
        self._count = 0
        self._available = False

    def structural_latency_samples(self) -> int:
        return int(self._config.get("window_size", 512)) - 1

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        """Process a causal frame on the same grid as the batch implementation."""
        if not np.isfinite(voltage):
            self.reset()
            return EstimatorOutput(frequency_hz=self._f_est, valid=False)
        self._samples.append(voltage)
        self._count += 1
        refilled = self._refill is None or self._refill.push(float(voltage))
        n = self._window_size
        if self._count >= n and (self._count - n) % (n // 2) == 0:
            frame = np.asarray(self._samples) * self._hann
            fs = float(self._config["fs"])
            self._available = (
                bool(np.ptp(self._samples) > 0)
                and np.ceil(self.MIN_VALID_FREQ_HZ * n / fs) * fs / n
                < self.MAX_VALID_FREQ_HZ
            )
            if self._available:
                self._f_est = self._fft_peak(frame, fs)
                if self._requires_in_band:
                    self._available = self._frame_in_band and oscillates(self._samples)
                if self._refill is not None and self._available:
                    self._available = self._refill.explains(
                        self._samples,
                        self._f_est,
                        fs,
                        self._hann,
                    )
        if not refilled:
            self._available = False
        return EstimatorOutput(frequency_hz=self._f_est, valid=bool(self._available))

    def run(self, v_array: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        """
        Process full waveform via sliding Hann-windowed FFT.

        Returns f_hat of same length as v_array.
        """
        self.reset()
        v = np.asarray(v_array, dtype=float)
        n = len(v)
        ws = self._window_size
        fs = float(self._config.get("fs", 10_000.0))

        out = np.full(n, self.NOMINAL_FREQ_HZ, dtype=float)
        if n < ws and self._hann_inverse:
            return out  # no complete Hann frame, as in update()
        if n < ws:
            out[:] = self._fft_peak(v, fs)
            return out

        hop = max(1, ws // 2)
        hann = np.hanning(ws)

        ends: list[int] = []
        freqs: list[float] = []

        for start in range(0, n - ws + 1, hop):
            frame = v[start : start + ws] * hann
            freqs.append(self._fft_peak(frame, fs))
            ends.append(start + ws - 1)

        if not ends:
            return out

        # Zero-order hold: each frame's estimate is valid from its window-end
        # to the next frame's window-end.  Samples before the first window-end
        # keep the nominal value — no causal estimate is available yet.
        ends_arr = np.array(ends, dtype=int)
        freqs_arr = np.array(freqs, dtype=float)
        for j in range(len(ends_arr)):
            i_start = ends_arr[j]
            i_end = ends_arr[j + 1] if j + 1 < len(ends_arr) else n
            out[i_start:i_end] = freqs_arr[j]
        return out

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _interpolate(self, alpha: float, beta: float, gamma: float) -> float:
        """Offset in bins from the magnitudes at bins k-1, k and k+1.

        For an isolated tone d bins above k, the large-N Hann main lobe gives
        magnitudes proportional to (1-d)(2-d), 4-d² and (1+d)(2+d). The
        historical parabola then returns 3d / (4(1-d²)), which equals d only
        at 0 and ±1/2. The three-point inverse returns d for |d| < 1.
        Neither expression accounts for the negative-frequency image.
        """
        if self._hann_inverse:
            total = alpha + 2.0 * beta + gamma
            return 2.0 * (gamma - alpha) / total if total > 1e-12 else 0.0
        denom = alpha - 2.0 * beta + gamma
        return 0.5 * (alpha - gamma) / denom if abs(denom) > 1e-12 else 0.0

    def _fft_peak(self, frame: np.ndarray[Any, Any], fs: float) -> float:
        """Interpolated FFT peak within the valid frequency band.

        ``_frame_in_band`` records whether the value is a peak of the frame
        inside the band rather than a substitute. For an isolated tone d bins
        from the selected bin, the large-N Hann magnitudes make
        |X[k-1]| - 2|X[k]| + |X[k+1]| proportional to 4(d² - 1) for |d| ≤ 1 and
        positive for 1 < |d| < 2. A negative value therefore means that the
        peak lies within one bin of k. The floor is the one already used by the
        interpolation.
        """
        self._frame_in_band = False
        spectrum = np.abs(np.fft.rfft(frame))
        n = len(frame)
        freq_bins = np.fft.rfftfreq(n, d=1.0 / fs)

        lo = int(np.searchsorted(freq_bins, self.MIN_VALID_FREQ_HZ))
        hi = int(np.searchsorted(freq_bins, self.MAX_VALID_FREQ_HZ))
        if hi <= lo or lo >= len(spectrum):
            return self.NOMINAL_FREQ_HZ

        sub = spectrum[lo:hi]
        peak_bin = lo + int(np.argmax(sub))

        if 1 <= peak_bin < len(spectrum) - 1:
            alpha = float(spectrum[peak_bin - 1])
            beta = float(spectrum[peak_bin])
            gamma = float(spectrum[peak_bin + 1])
            delta = self._interpolate(alpha, beta, gamma)
            curvature = alpha - 2.0 * beta + gamma
        else:
            delta = 0.0
            curvature = 0.0

        f_hat = (peak_bin + delta) * fs / n
        if not (self.MIN_VALID_FREQ_HZ < f_hat < self.MAX_VALID_FREQ_HZ):
            return self.NOMINAL_FREQ_HZ
        self._frame_in_band = curvature < -1e-12
        return float(f_hat)

    # Backward-compat
    def _step(self, v_sample: float) -> float:
        return self._f_est
