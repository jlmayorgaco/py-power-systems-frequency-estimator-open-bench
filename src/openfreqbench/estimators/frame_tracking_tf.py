"""Windowed Taylor-Fourier frequency tracking for single-phase waveforms."""

from __future__ import annotations

from collections import deque
import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate


class TaylorFourierFrameEstimator:
    """Estimate a fundamental phasor and its local derivatives per frame.

    The fundamental is represented by a complex polynomial envelope of order
    ``order`` around the frame midpoint. Optional harmonics are fitted as
    constant nuisance phasors. Frames are causal in availability and centered
    in represented time. This class is a frame estimator, not a sample-wise
    ``BaseEstimator`` implementation.
    """

    def __init__(
        self,
        *,
        fs_hz: float,
        nominal_freq_hz: float = 60.0,
        window_s: float = 0.2,
        report_rate_hz: float = 10.0,
        order: int = 2,
        harmonics: tuple[int, ...] = (),
        voltage_base_v_rms: float = 1.0,
    ) -> None:
        values = (fs_hz, nominal_freq_hz, window_s, report_rate_hz, voltage_base_v_rms)
        if not all(math.isfinite(value) and value > 0 for value in values):
            raise ValueError(
                "rates, window, and voltage base must be positive and finite",
            )
        if isinstance(order, bool) or not isinstance(order, int) or not 0 <= order <= 3:
            raise ValueError("order must be an integer from 0 through 3")
        if any(
            isinstance(h, bool) or not isinstance(h, int) or h < 2 for h in harmonics
        ):
            raise ValueError("harmonics must contain integer orders of at least 2")
        if len(set(harmonics)) != len(harmonics):
            raise ValueError("harmonic orders must be unique")
        if (
            max((nominal_freq_hz, *(h * nominal_freq_hz for h in harmonics)))
            >= fs_hz / 2
        ):
            raise ValueError(
                "fundamental and harmonic components must be below Nyquist",
            )
        samples = round(fs_hz * window_s)
        hop = round(fs_hz / report_rate_hz)
        if samples < max(
            8,
            2 * (2 * (order + 1) + 2 * len(harmonics)),
        ) or not math.isclose(
            samples,
            fs_hz * window_s,
            abs_tol=1e-8,
        ):
            raise ValueError(
                "window must contain enough exact samples for the requested model",
            )
        if hop < 1 or not math.isclose(hop, fs_hz / report_rate_hz, abs_tol=1e-8):
            raise ValueError("report rate must yield an integer sample hop")
        self.fs_hz = float(fs_hz)
        self.nominal_freq_hz = float(nominal_freq_hz)
        self.window_samples = int(samples)
        self.hop_samples = int(hop)
        self.order = order
        self.harmonics = harmonics
        self.voltage_base_v_rms = float(voltage_base_v_rms)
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
        """Consume one sample and return a frame on the configured cadence."""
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
        self._times.append(float(timestamp_s))
        self._values.append(float(voltage))
        self._index += 1
        self._last_time = float(timestamp_s)
        if self._index < self._next_report:
            return None
        self._next_report += self.hop_samples
        times = np.asarray(self._times, dtype=float)
        values = np.asarray(self._values, dtype=float)
        midpoint = float((times[0] + times[-1]) / 2.0)
        tau = times - midpoint
        omega = 2.0 * np.pi * self.nominal_freq_hz
        columns: list[NDArray[np.float64]] = []
        for harmonic in (1, *self.harmonics):
            angle = harmonic * omega * tau
            for power in range(self.order + 1):
                envelope = tau**power
                columns.extend((envelope * np.cos(angle), -envelope * np.sin(angle)))
        design = np.column_stack(columns)
        coefficients, *_ = np.linalg.lstsq(design, values, rcond=None)
        envelope = np.asarray(
            [
                coefficients[2 * power] + 1j * coefficients[2 * power + 1]
                for power in range(self.order + 1)
            ],
            dtype=complex,
        )
        c0 = envelope[0]
        if abs(c0) < 1e-12:
            return self._invalid_frame(times, midpoint)
        ratio = envelope[1] / c0 if self.order >= 1 else 0j
        frequency = self.nominal_freq_hz + float(ratio.imag / (2.0 * np.pi))
        if self.order >= 2:
            second_phase_derivative = 2.0 * envelope[2] / c0 - ratio**2
            rocof = float(second_phase_derivative.imag / (2.0 * np.pi))
        else:
            rocof = 0.0
        phasor = (
            c0
            / np.sqrt(2.0)
            * np.exp(1j * 2.0 * np.pi * self.nominal_freq_hz * midpoint)
        )
        phasor *= self.voltage_base_v_rms
        return FrameTrackingEstimate(
            method=f"TF-{self.order}",
            available_time_s=float(times[-1]),
            represented_time_s=midpoint,
            support_start_s=float(times[0]),
            support_end_s=float(times[-1]),
            availability_age_s=float(times[-1] - midpoint),
            phasor_v_rms=complex(phasor),
            frequency_hz=frequency,
            rocof_hz_s=rocof,
            valid=math.isfinite(frequency) and math.isfinite(rocof),
        )

    @staticmethod
    def _invalid_frame(
        times: NDArray[np.float64],
        midpoint: float,
    ) -> FrameTrackingEstimate:
        return FrameTrackingEstimate(
            method="TF-invalid",
            available_time_s=float(times[-1]),
            represented_time_s=midpoint,
            support_start_s=float(times[0]),
            support_end_s=float(times[-1]),
            availability_age_s=float(times[-1] - midpoint),
            phasor_v_rms=None,
            frequency_hz=None,
            rocof_hz_s=None,
            valid=False,
        )
