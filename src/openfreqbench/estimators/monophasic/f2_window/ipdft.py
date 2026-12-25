"""
estimators/monophasic/f2_window/ipdft.py  [CANONICAL]

IpDFTEstimator — Interpolated DFT with a Hann window and two-point interpolation.

Algorithm
─────────
  1. Divide the signal into overlapping frames (window_size, 50% hop).
  2. Per frame:
       a. Apply a Hann window.
       b. Compute the one-sided DFT via rfft.
       c. Find the peak bin k_max in [f_min, f_max] by magnitude.
       d. Identify the adjacent bin with greater magnitude:
            k_adj = k_max+1  if |X[k_max+1]| ≥ |X[k_max-1]|
                    k_max-1  otherwise
       e. Apply the two-point interpolation:
            sign  = +1 if k_adj > k_max else -1
            rho   = |X[k_adj]| / |X[k_max]|
            δ     = sign · rho / (1 + rho)          legacy-v1 (default)
            δ     = sign · (2 rho - 1) / (rho + 1)  hann-v1
            f̂    = (k_max + δ) · fs / N
          legacy-v1 is the rectangular-window formula. On a Hann spectrum it
          misplaces a tone d bins from its nearest bin (0 ≤ d ≤ 1/2) by
          (1 - 2d)/3 bins, away from that bin. See docs/next/IPDFT291.md.
  3. Each output sample holds the most recent completed frame's estimate
     (zero-order hold; fully causal).

Complexity:  O(N log N) per frame.
Latency:     window_size - 1 samples (fully causal).

References
──────────
  Grandke, T. (1983). "Interpolation algorithms for discrete Fourier
  transforms of weighted signals." IEEE Trans. Instrum. Meas., 32(2), 350-355.

  Toscani, S., Muscas, C., Pegoraro, P.A. (2012). "Design and performance
  comparison of PMU algorithms for smart grid applications." IEEE Trans.
  Instrum. Meas., 61(8), 2284-2293.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np
from numpy.typing import NDArray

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


class IpDFTEstimator(BaseEstimator):
    """
    Hann-windowed Interpolated DFT (IpDFT) frequency estimator.

    Frames have length ``window_size`` and hop ``max(1, window_size // 2)``.
    The first estimate becomes valid at input index ``window_size - 1`` and
    is timestamped at that final input sample. ``update()`` preserves state
    across arbitrary call partitions; ``run_with_mask()`` exposes availability.

    The optional ``interpolation_policy`` selects the two-point correction.
    ``"legacy-v1"`` (default) preserves the published outputs, which are biased
    by up to about a third of a bin. ``"hann-v1"`` applies the correction for the
    Hann window. Framing, availability and the validity mask are the same.

    The optional ``validity_policy`` selects the mask only, never the frequency.
    "legacy-v1" (default) marks every sample after the first frame. "in-band-v1"
    withdraws validity while the last frame is constant or non-finite, has no
    spectral peak next to the band bins, or its estimate leaves the band.
    "explained-refill-v2" also requires that one tone explains enough of the
    Hann-weighted frame, and a refilled frame after a dropout (#312).
    """

    SPEC = EstimatorSpec(
        name="IpDFT",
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
        return {"fs": 10_000.0, "window_size": 1024}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="window_size",
                    default=1024,
                    type="int",
                    values=[256, 512, 1024, 2048, 4096],
                    description=(
                        "DFT frame length (samples).  Larger → finer frequency "
                        "resolution, higher latency, slower transient response. "
                        "At fs=10 kHz: 1024→102.4 ms, 512→51.2 ms."
                    ),
                ),
            ],
            objective="RMSE_HZ",
        )

    def reset(self) -> None:
        self._window_size: int = int(self._config.get("window_size", 1024))
        self._fs_hz: float = float(self._config.get("fs", 10_000.0))
        if self._window_size < 2:
            raise ValueError("window_size must be at least two samples")
        if not np.isfinite(self._fs_hz) or self._fs_hz <= 0:
            raise ValueError("fs must be finite and positive")
        policy = self._config.get("interpolation_policy", "legacy-v1")
        if policy not in ("legacy-v1", "hann-v1"):
            raise ValueError(f"Unknown IpDFT interpolation_policy: {policy!r}")
        self._hann_interpolation: bool = policy == "hann-v1"
        self._requires_in_band = requires_in_band(self._config, "IpDFT")
        self._refill = frame_support(self._config, self._window_size)
        self._frame_in_band = False
        self._hop: int = max(1, self._window_size // 2)
        self._samples: deque[float] = deque(maxlen=self._window_size)
        self._sample_count: int = 0
        self._next_frame_end: int = self._window_size - 1
        self._f_est: float = self.NOMINAL_FREQ_HZ
        self._has_estimate: bool = False

    def structural_latency_samples(self) -> int:
        return int(self._config.get("window_size", 1024)) - 1

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        """Consume one sample and publish only a completed causal frame."""
        del timestamp  # Availability is the current sample index on the configured regular grid.
        self._samples.append(float(voltage))
        index = self._sample_count
        self._sample_count += 1
        refilled = self._refill is None or self._refill.push(float(voltage))
        if index == self._next_frame_end:
            frame = np.asarray(self._samples, dtype=float)
            self._f_est = self._ipdft_frame(
                frame * np.hanning(self._window_size),
                self._fs_hz,
            )
            self._has_estimate = not self._requires_in_band or (
                self._frame_in_band and oscillates(self._samples)
            )
            if self._refill is not None and self._has_estimate:
                self._has_estimate = self._refill.explains(
                    frame,
                    self._f_est,
                    self._fs_hz,
                    np.hanning(self._window_size),
                )
            self._next_frame_end += self._hop
        if not refilled:
            self._has_estimate = False
        return EstimatorOutput(frequency_hz=self._f_est, valid=self._has_estimate)

    def run(self, v_array: np.ndarray[Any, Any]) -> NDArray[np.float64]:
        """Return values on the input grid; use run_with_mask for scoring."""
        estimates, _ = self.run_with_mask(v_array)
        return estimates

    def run_with_mask(
        self,
        v_array: np.ndarray[Any, Any],
    ) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
        """Return zero-order-held estimates and a mask aligned to input times.

        The first valid output is at index ``window_size - 1``; each later
        frame becomes available every half-window. Incomplete startup values
        remain nominal and invalid rather than using future samples.
        """
        self.reset()
        v = np.asarray(v_array, dtype=float)
        output = [
            self.update(float(sample), timestamp=index / self._fs_hz)
            for index, sample in enumerate(v)
        ]
        return (
            np.asarray([item.frequency_hz for item in output], dtype=float),
            np.asarray([item.valid for item in output], dtype=bool),
        )

    # ── Internal algorithm ────────────────────────────────────────────────────

    def _ipdft_frame(self, frame: NDArray[np.float64], fs: float) -> float:
        """Two-point IpDFT on one (already Hann-windowed) frame.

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
        k_max = lo + int(np.argmax(sub))

        left_mag = spectrum[k_max - 1] if k_max > 0 else 0.0
        right_mag = spectrum[k_max + 1] if k_max < len(spectrum) - 1 else 0.0

        curvature = left_mag - 2.0 * spectrum[k_max] + right_mag
        if right_mag >= left_mag:
            sign = 1.0
            adj_mag = right_mag
        else:
            sign = -1.0
            adj_mag = left_mag

        denom = float(spectrum[k_max]) + float(adj_mag)
        if self._hann_interpolation:
            # (2 rho - 1) / (rho + 1) with rho = adjacent / peak.
            adj_mag = 2.0 * adj_mag - spectrum[k_max]
        delta = sign * adj_mag / denom if denom > 1e-12 else 0.0

        f_hat = (k_max + delta) * fs / n
        if not (self.MIN_VALID_FREQ_HZ < f_hat < self.MAX_VALID_FREQ_HZ):
            return self.NOMINAL_FREQ_HZ
        self._frame_in_band = bool(curvature < -1e-12)
        return float(f_hat)

    # Backward-compat
    def _step(self, v_sample: float) -> float:
        return self._f_est
