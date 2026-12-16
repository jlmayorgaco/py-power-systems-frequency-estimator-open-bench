"""Four-state discrete Kalman tracker for a complex fundamental envelope."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate


class KalmanPhasorTracker:
    """Track ``[real, imag, d_real, d_imag]`` of a nominal-carrier envelope.

    The measured voltage is the real projection of the complex envelope on a
    fixed nominal carrier. A constant-envelope-derivative transition is used
    between samples, with continuous white acceleration process covariance.
    The output phasor and frequency are estimates only; no truth is consumed.
    """

    def __init__(
        self,
        *,
        fs_hz: float,
        nominal_freq_hz: float = 60.0,
        measurement_variance: float = 0.01,
        process_acceleration_spectral_density: float = 1.0,
        initial_covariance: float = 10.0,
        voltage_base_v_rms: float = 1.0,
        report_rate_hz: float | None = None,
    ) -> None:
        numeric = (
            fs_hz,
            nominal_freq_hz,
            measurement_variance,
            process_acceleration_spectral_density,
            initial_covariance,
            voltage_base_v_rms,
        )
        if not all(math.isfinite(value) and value > 0 for value in numeric):
            raise ValueError(
                "rates, variances, and voltage base must be positive and finite",
            )
        if nominal_freq_hz >= fs_hz / 2:
            raise ValueError("nominal frequency must be below Nyquist")
        rate = fs_hz if report_rate_hz is None else report_rate_hz
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("report_rate_hz must be positive and finite")
        hop = round(fs_hz / rate)
        if hop < 1 or not math.isclose(hop, fs_hz / rate, abs_tol=1e-8):
            raise ValueError("report rate must yield an integer sample hop")
        self.fs_hz = float(fs_hz)
        self.nominal_freq_hz = float(nominal_freq_hz)
        self.measurement_variance = float(measurement_variance)
        self.process_acceleration_spectral_density = float(
            process_acceleration_spectral_density,
        )
        self.voltage_base_v_rms = float(voltage_base_v_rms)
        self._initial_covariance = float(initial_covariance)
        self.hop_samples = int(hop)
        self._x = np.zeros(4, dtype=float)
        self._P = np.eye(4, dtype=float) * initial_covariance
        self._index = -1
        self._next_report = 0
        self._last_time: float | None = None
        self._first_time: float | None = None

    def reset(self) -> None:
        """Reset state, covariance, and sample timing."""
        self._x[:] = 0.0
        self._P[:] = np.eye(4) * self._initial_covariance
        self._index = -1
        self._next_report = 0
        self._last_time = None
        self._first_time = None

    def update(
        self,
        voltage: float,
        timestamp_s: float,
    ) -> FrameTrackingEstimate | None:
        """Update one sample and return output at the configured report cadence."""
        if not math.isfinite(voltage) or not math.isfinite(timestamp_s):
            raise ValueError("voltage and timestamp must be finite")
        dt = 1.0 / self.fs_hz
        if self._last_time is not None and not math.isclose(
            timestamp_s - self._last_time,
            dt,
            rel_tol=1e-7,
            abs_tol=1e-12,
        ):
            raise ValueError(
                "timestamps must be monotonic at the configured sample rate",
            )
        if self._first_time is None:
            self._first_time = float(timestamp_s)
        self._index += 1
        transition = np.eye(4)
        transition[0, 2] = dt
        transition[1, 3] = dt
        acceleration = self.process_acceleration_spectral_density
        block = acceleration * np.array(
            [[dt**3 / 3.0, dt**2 / 2.0], [dt**2 / 2.0, dt]],
            dtype=float,
        )
        process: NDArray[np.float64] = np.zeros((4, 4), dtype=float)
        process[np.ix_([0, 2], [0, 2])] = block
        process[np.ix_([1, 3], [1, 3])] = block
        self._x = transition @ self._x
        self._P = transition @ self._P @ transition.T + process
        angle = 2.0 * np.pi * self.nominal_freq_hz * timestamp_s
        measurement = np.array([[np.cos(angle), -np.sin(angle), 0.0, 0.0]])
        innovation = float(voltage - (measurement @ self._x).item())
        innovation_variance = float(
            (measurement @ self._P @ measurement.T).item() + self.measurement_variance,
        )
        gain = (self._P @ measurement.T) / innovation_variance
        self._x += gain[:, 0] * innovation
        identity_update = np.eye(4) - gain @ measurement
        self._P = (
            identity_update @ self._P @ identity_update.T
            + self.measurement_variance * (gain @ gain.T)
        )
        self._last_time = float(timestamp_s)
        if self._index < self._next_report:
            return None
        self._next_report += self.hop_samples
        amplitude_sq = float(self._x[0] ** 2 + self._x[1] ** 2)
        if amplitude_sq <= 1e-8:
            return None
        frequency = self.nominal_freq_hz + float(
            (self._x[0] * self._x[3] - self._x[1] * self._x[2])
            / (amplitude_sq * 2.0 * np.pi),
        )
        phasor = complex(self._x[0], self._x[1])
        phasor *= self.voltage_base_v_rms / np.sqrt(2.0)
        start = float(self._first_time)
        return FrameTrackingEstimate(
            method="KalmanPhasor",
            available_time_s=float(timestamp_s),
            represented_time_s=float(timestamp_s),
            support_start_s=start,
            support_end_s=float(timestamp_s),
            availability_age_s=0.0,
            phasor_v_rms=complex(phasor),
            frequency_hz=frequency,
            rocof_hz_s=None,
            valid=bool(40.0 <= frequency <= 80.0 and np.isfinite(self._P).all()),
        )
