"""Causal conversion of phase-tracking outputs into time-aligned PMU-like frames."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

import numpy as np

from openfreqbench.core.pmu_frames import PMU_Output
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import EstimatorOutput


@dataclass(frozen=True)
class FrameTrackingEstimate:
    """One causal frame result; availability and represented times are distinct."""

    method: str
    available_time_s: float
    represented_time_s: float
    support_start_s: float
    support_end_s: float
    availability_age_s: float
    phasor_v_rms: complex | None
    frequency_hz: float | None
    rocof_hz_s: float | None
    valid: bool

    def to_pmu_output(self, *, delivery_s: float | None = None) -> PMU_Output:
        """Encode frequency, real/imaginary RMS voltage and optional RoCoF.

        The timestamp is the represented instant. Availability bounds a
        measured delivery time but does not substitute for that measurement.
        """
        phasor = self.phasor_v_rms
        if not self.valid or self.frequency_hz is None or phasor is None:
            raise ValueError("A valid frame with frequency and phasor is required")
        if delivery_s is not None and delivery_s < self.available_time_s:
            raise ValueError("Delivery cannot precede the last input sample")
        values: tuple[float, ...] = (self.frequency_hz, phasor.real, phasor.imag)
        if self.rocof_hz_s is not None:
            values += (self.rocof_hz_s,)
        return PMU_Output(self.represented_time_s, values, delivery_s)


class PhaseFrameTracker:
    """Form RMS phasor, frequency and RoCoF frames from causal phase outputs.

    A local quadratic is fit to unwrapped estimator phase on a trailing input
    window. Its derivatives describe the window midpoint; the frame is only
    available at the last sample. `voltage_base_v_rms` converts the estimator's
    peak per-unit amplitude to RMS volts. The adapter never accepts signal
    truth and does not tune its estimator.
    """

    def __init__(
        self,
        estimator: BaseEstimator,
        *,
        fs_hz: float,
        window_s: float,
        report_rate_hz: float,
        voltage_base_v_rms: float,
    ) -> None:
        if not all(
            math.isfinite(value) and value > 0
            for value in (
                fs_hz,
                window_s,
                report_rate_hz,
                voltage_base_v_rms,
            )
        ):
            raise ValueError(
                "sampling/window/report rates and voltage base must be positive and finite",
            )
        window_samples = round(fs_hz * window_s)
        hop_samples = round(fs_hz / report_rate_hz)
        if window_samples < 3 or not math.isclose(
            window_samples,
            fs_hz * window_s,
            abs_tol=1e-8,
        ):
            raise ValueError("window_s must contain at least three exact samples")
        if hop_samples < 1 or not math.isclose(
            hop_samples,
            fs_hz / report_rate_hz,
            abs_tol=1e-8,
        ):
            raise ValueError(
                "report_rate_hz must divide the sample rate into an integer hop",
            )
        self.estimator = estimator
        self.fs_hz = float(fs_hz)
        self.window_samples = int(window_samples)
        self.hop_samples = int(hop_samples)
        self.voltage_base_v_rms = float(voltage_base_v_rms)
        self._times: deque[float] = deque(maxlen=self.window_samples)
        self._phases: deque[float] = deque(maxlen=self.window_samples)
        self._amplitudes: deque[float] = deque(maxlen=self.window_samples)
        self._valid: deque[bool] = deque(maxlen=self.window_samples)
        self._index = -1
        self._next_report_index = self.window_samples - 1
        self._last_time: float | None = None

    def reset(self) -> None:
        """Reset the wrapped estimator and the frame timing state."""
        self.estimator.reset()
        self._times.clear()
        self._phases.clear()
        self._amplitudes.clear()
        self._valid.clear()
        self._index = -1
        self._next_report_index = self.window_samples - 1
        self._last_time = None

    def update(
        self,
        voltage: float,
        timestamp_s: float,
    ) -> FrameTrackingEstimate | None:
        """Consume one sample and report only on complete-window cadence."""
        if not math.isfinite(voltage) or not math.isfinite(timestamp_s):
            raise ValueError("voltage and timestamp must be finite")
        expected_dt = 1.0 / self.fs_hz
        if self._last_time is not None and not math.isclose(
            timestamp_s - self._last_time,
            expected_dt,
            rel_tol=1e-7,
            abs_tol=1e-12,
        ):
            raise ValueError(
                "timestamps must be monotonic and match the configured sample rate",
            )
        result: EstimatorOutput = self.estimator.update(
            float(voltage),
            float(timestamp_s),
        )
        self._index += 1
        self._last_time = float(timestamp_s)
        self._times.append(float(timestamp_s))
        self._phases.append(float(result.phase_rad))
        self._amplitudes.append(float(result.amplitude_pu))
        self._valid.append(
            bool(
                result.valid
                and math.isfinite(result.phase_rad)
                and math.isfinite(result.frequency_hz)
                and math.isfinite(result.amplitude_pu)
                and result.amplitude_pu > 0,
            ),
        )
        if self._index < self._next_report_index:
            return None
        self._next_report_index += self.hop_samples
        times = np.asarray(self._times, dtype=float)
        represented_time = float((times[0] + times[-1]) / 2.0)
        valid = len(self._valid) == self.window_samples and all(self._valid)
        if not valid:
            return FrameTrackingEstimate(
                method=self.estimator.NAME,
                available_time_s=float(timestamp_s),
                represented_time_s=represented_time,
                support_start_s=float(times[0]),
                support_end_s=float(times[-1]),
                availability_age_s=float(timestamp_s - represented_time),
                phasor_v_rms=None,
                frequency_hz=None,
                rocof_hz_s=None,
                valid=False,
            )
        phase = np.unwrap(np.asarray(self._phases, dtype=float))
        amplitudes = np.asarray(self._amplitudes, dtype=float)
        centered_time = times - represented_time
        design = np.column_stack(
            (np.ones(self.window_samples), centered_time, centered_time**2),
        )
        coefficients, *_ = np.linalg.lstsq(design, phase, rcond=None)
        phase_mid_rad = float(coefficients[0] % (2.0 * np.pi))
        frequency_hz = float(coefficients[1] / (2.0 * np.pi))
        rocof_hz_s = float(coefficients[2] / np.pi)
        amplitude_rms_v = float(
            np.mean(amplitudes) / np.sqrt(2.0) * self.voltage_base_v_rms,
        )
        phasor = amplitude_rms_v * np.exp(1j * phase_mid_rad)
        return FrameTrackingEstimate(
            method=self.estimator.NAME,
            available_time_s=float(timestamp_s),
            represented_time_s=represented_time,
            support_start_s=float(times[0]),
            support_end_s=float(times[-1]),
            availability_age_s=float(timestamp_s - represented_time),
            phasor_v_rms=complex(phasor),
            frequency_hz=frequency_hz,
            rocof_hz_s=rocof_hz_s,
            valid=True,
        )
