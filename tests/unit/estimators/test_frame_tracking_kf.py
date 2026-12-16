"""Frame output checks for the four-state complex-envelope Kalman tracker."""

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate
from openfreqbench.estimators.frame_tracking_kf import KalmanPhasorTracker


def _signals(
    duration_s: float,
    fs_hz: float,
    *,
    step: bool,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.complex128]]:
    times = np.arange(int(duration_s * fs_hz), dtype=float) / fs_hz
    event_phase = np.maximum(times - 1.0, 0.0) if step else 0.0
    phase = 2.0 * np.pi * (60.0 * times + event_phase) + 0.4
    signal = np.sin(phase)
    # Synchronous reference phasor for x=sin(phase), in RMS units.
    reference = np.exp(
        1j * (phase - 2.0 * np.pi * 60.0 * times - np.pi / 2.0),
    ) / np.sqrt(2.0)
    return times, signal, reference


def _run(
    signal: NDArray[np.float64],
    times: NDArray[np.float64],
) -> list[FrameTrackingEstimate]:
    tracker = KalmanPhasorTracker(
        fs_hz=10_000.0,
        measurement_variance=0.01,
        process_acceleration_spectral_density=100.0,
        report_rate_hz=200.0,
    )
    return [
        frame
        for frame in (
            tracker.update(float(value), float(timestamp))
            for value, timestamp in zip(signal, times, strict=True)
        )
        if frame is not None and frame.valid
    ]


def test_steady_sixty_hz_tone_tve_is_below_one_percent() -> None:
    times, signal, reference = _signals(1.0, 10_000.0, step=False)
    frames = [frame for frame in _run(signal, times) if frame.represented_time_s >= 0.5]
    references = np.asarray(
        [reference[round(frame.represented_time_s * 10_000.0)] for frame in frames],
    )
    estimates = np.asarray([frame.phasor_v_rms for frame in frames])
    tve = np.abs(estimates - references) / np.abs(references)
    assert frames
    assert float(np.max(tve)) < 0.01


def test_frequency_step_phasor_recovers_within_three_cycles() -> None:
    times, signal, reference = _signals(1.2, 10_000.0, step=True)
    frames = [
        frame
        for frame in _run(signal, times)
        if 1.05 <= frame.represented_time_s <= 1.05 + 3.0 / 60.0
    ]
    references = np.asarray(
        [reference[round(frame.represented_time_s * 10_000.0)] for frame in frames],
    )
    estimates = np.asarray([frame.phasor_v_rms for frame in frames])
    tve = np.abs(estimates - references) / np.abs(references)
    assert frames
    assert float(np.max(tve)) < 0.01
    assert frames[-1].frequency_hz is not None
    assert abs(frames[-1].frequency_hz - 61.0) < 0.05


def test_four_state_kalman_covariance_and_noise_parameters() -> None:
    tracker = KalmanPhasorTracker(
        fs_hz=10_000.0,
        measurement_variance=0.02,
        process_acceleration_spectral_density=5.0,
        initial_covariance=4.0,
    )
    assert tracker.measurement_variance == 0.02
    assert tracker.process_acceleration_spectral_density == 5.0
    assert tracker._x.shape == (4,)
    assert tracker._P.shape == (4, 4)
    assert np.allclose(tracker._P, tracker._P.T)
