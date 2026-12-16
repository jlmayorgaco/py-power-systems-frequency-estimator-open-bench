"""Window-corrected interpolated DFT estimator for frame frequency."""

from __future__ import annotations

from collections import deque
import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate


class IpDftFrameEstimator:
    """Refine an FFT peak against the exact selected-window DTFT response.

    The initial FFT identifies the frequency cell. A bounded scalar maximizer
    then refines it with a window-weighted sinusoid model, which corrects the
    leakage shape for the selected rectangular or Hann window. A DC nuisance
    term prevents offset leakage from biasing the tone fit.
    This is an isolated-tone frame estimator; it does not return phase-derived
    RoCoF or claim immunity to nearby tones and interharmonics.
    """

    def __init__(
        self,
        *,
        fs_hz: float,
        window_samples: int,
        window: str = "hann",
        min_freq_hz: float = 40.0,
        max_freq_hz: float = 80.0,
        report_rate_hz: float | None = None,
    ) -> None:
        if not math.isfinite(fs_hz) or fs_hz <= 0:
            raise ValueError("fs_hz must be positive and finite")
        if isinstance(window_samples, bool) or window_samples < 8:
            raise ValueError("window_samples must be an integer of at least 8")
        if window not in {"hann", "rectangular"}:
            raise ValueError("window must be 'hann' or 'rectangular'")
        if not (0 < min_freq_hz < max_freq_hz < fs_hz / 2):
            raise ValueError(
                "frequency search limits must be positive and below Nyquist",
            )
        rate = fs_hz / window_samples if report_rate_hz is None else report_rate_hz
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("report_rate_hz must be positive and finite")
        hop = round(fs_hz / rate)
        if hop < 1 or not math.isclose(hop, fs_hz / rate, abs_tol=1e-8):
            raise ValueError("report rate must yield an integer sample hop")
        self.fs_hz = float(fs_hz)
        self.window_samples = int(window_samples)
        self.window_name = window
        self.min_freq_hz = float(min_freq_hz)
        self.max_freq_hz = float(max_freq_hz)
        self.hop_samples = int(hop)
        self._window = (
            np.hanning(self.window_samples)
            if window == "hann"
            else np.ones(self.window_samples)
        )
        self._times: deque[float] = deque(maxlen=self.window_samples)
        self._values: deque[float] = deque(maxlen=self.window_samples)
        self._index = -1
        self._next_report = self.window_samples - 1
        self._last_time: float | None = None

    def update(
        self,
        voltage: float,
        timestamp_s: float,
    ) -> FrameTrackingEstimate | None:
        """Consume one sample and estimate frequency on complete frames."""
        if not math.isfinite(voltage) or not math.isfinite(timestamp_s):
            raise ValueError("voltage and timestamp must be finite")
        if self._last_time is not None and not math.isclose(
            timestamp_s - self._last_time,
            1.0 / self.fs_hz,
            rel_tol=1e-7,
            abs_tol=1e-12,
        ):
            raise ValueError(
                "timestamps must be monotonic at the configured sample rate",
            )
        self._values.append(float(voltage))
        self._times.append(float(timestamp_s))
        self._index += 1
        self._last_time = float(timestamp_s)
        if self._index < self._next_report:
            return None
        self._next_report += self.hop_samples
        values = np.asarray(self._values, dtype=float)
        times = np.asarray(self._times, dtype=float)
        frequency = self._interpolated_peak(values)
        midpoint = float((times[0] + times[-1]) / 2.0)
        phase = np.angle(
            np.sum(values * self._window * np.exp(-2j * np.pi * frequency * times)),
        )
        rms_amplitude = float(
            2.0
            * abs(
                np.sum(values * self._window * np.exp(-2j * np.pi * frequency * times)),
            )
            / np.sum(self._window)
            / np.sqrt(2.0),
        )
        phasor = rms_amplitude * np.exp(1j * phase)
        return FrameTrackingEstimate(
            method=f"IpDFT-{self.window_name}",
            available_time_s=float(times[-1]),
            represented_time_s=midpoint,
            support_start_s=float(times[0]),
            support_end_s=float(times[-1]),
            availability_age_s=float(times[-1] - midpoint),
            phasor_v_rms=complex(phasor),
            frequency_hz=frequency,
            rocof_hz_s=None,
            valid=math.isfinite(frequency),
        )

    def _interpolated_peak(self, values: NDArray[np.float64]) -> float:
        weighted = values * np.sqrt(self._window)
        count = len(weighted)
        spectrum = np.fft.rfft(weighted)
        frequencies = np.fft.rfftfreq(count, d=1.0 / self.fs_hz)
        lower = int(np.searchsorted(frequencies, self.min_freq_hz))
        upper = int(np.searchsorted(frequencies, self.max_freq_hz, side="right"))
        peak_bin = lower + int(np.argmax(np.abs(spectrum[lower:upper])))
        bin_width = self.fs_hz / count
        left = max(self.min_freq_hz, frequencies[peak_bin] - bin_width)
        right = min(self.max_freq_hz, frequencies[peak_bin] + bin_width)
        sample_index = np.arange(count, dtype=float)

        def fit_score(freq_hz: float) -> float:
            angle = 2.0 * np.pi * freq_hz * sample_index / self.fs_hz
            design = np.column_stack((np.cos(angle), np.sin(angle), np.ones(count)))
            weighted_design = design * np.sqrt(self._window)[:, None]
            coefficients, *_ = np.linalg.lstsq(weighted_design, weighted, rcond=None)
            residual = weighted - weighted_design @ coefficients
            return float(np.sum(residual**2))

        # Golden-section refinement of the continuous-frequency windowed DFT.
        ratio = (np.sqrt(5.0) - 1.0) / 2.0
        x1 = right - ratio * (right - left)
        x2 = left + ratio * (right - left)
        p1, p2 = fit_score(x1), fit_score(x2)
        for _ in range(48):
            if p1 > p2:
                left, x1, p1 = x1, x2, p2
                x2 = left + ratio * (right - left)
                p2 = fit_score(x2)
            else:
                right, x2, p2 = x2, x1, p1
                x1 = right - ratio * (right - left)
                p1 = fit_score(x1)
        return float((left + right) / 2.0)
