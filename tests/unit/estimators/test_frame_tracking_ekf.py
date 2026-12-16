"""EKF frame-level checks on analytic synthetic signals."""

import numpy as np

from openfreqbench.estimators.frame_tracking import (
    FrameTrackingEstimate,
    PhaseFrameTracker,
)
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator


def _run_ramp(*, noise_seed: int | None) -> list[FrameTrackingEstimate]:
    fs_hz = 10_000.0
    duration_s = 2.0
    times = np.arange(int(fs_hz * duration_s), dtype=float) / fs_hz
    phase = 2.0 * np.pi * (60.0 * times + times**2 / 2.0)
    signal = np.sin(phase)
    if noise_seed is not None:
        # A unit peak sine has RMS 1/sqrt(2); sigma=sqrt(0.05) gives 10 dB SNR.
        rng = np.random.default_rng(noise_seed)
        signal = signal + rng.normal(0.0, np.sqrt(0.05), size=times.size)
    estimator = EKFFreqEstimator(config={"fs": fs_hz, "q_omega": 1.0, "r": 0.01})
    tracker = PhaseFrameTracker(
        estimator,
        fs_hz=fs_hz,
        window_s=0.5,
        report_rate_hz=20.0,
        voltage_base_v_rms=1.0,
    )
    frames = [
        tracker.update(float(value), float(time))
        for value, time in zip(signal, times, strict=True)
    ]
    return [
        frame
        for frame in frames
        if frame is not None and frame.valid and frame.represented_time_s >= 1.0
    ]


def test_ekf_ramp_rocof_error_is_below_one_hundredth_hz_per_second() -> None:
    frames = _run_ramp(noise_seed=None)
    assert len(frames) >= 10
    assert all(frame.rocof_hz_s is not None for frame in frames)
    errors = np.asarray(
        [frame.rocof_hz_s - 1.0 for frame in frames if frame.rocof_hz_s is not None],
    )
    assert float(np.sqrt(np.mean(errors**2))) < 1e-2


def test_ekf_remains_finite_and_bounded_at_ten_db_snr() -> None:
    frames = _run_ramp(noise_seed=1234)
    assert len(frames) >= 10
    assert all(
        frame.frequency_hz is not None and frame.rocof_hz_s is not None
        for frame in frames
    )
    frequencies = np.asarray(
        [frame.frequency_hz for frame in frames if frame.frequency_hz is not None],
    )
    rocof = np.asarray(
        [frame.rocof_hz_s for frame in frames if frame.rocof_hz_s is not None],
    )
    assert np.isfinite(frequencies).all()
    assert np.isfinite(rocof).all()
    assert np.all((frequencies >= 40.0) & (frequencies <= 80.0))
    assert np.all(np.abs(rocof) < 20.0)


def test_ekf_state_covariance_and_noise_parameters_are_configurable() -> None:
    estimator = EKFFreqEstimator(config={"fs": 10_000.0, "q_omega": 0.5, "r": 0.02})
    assert estimator._q_w == 0.5
    assert estimator._r == 0.02
    assert estimator._measurement_jacobian(0.3).shape == (1, 2)
    for index in range(100):
        estimator.update(float(np.sin(2.0 * np.pi * 60.0 * index / 10_000.0)))
    assert estimator._x.shape == (2,)
    assert estimator._P.shape == (2, 2)
    assert np.isfinite(estimator._P).all()
    assert np.allclose(estimator._P, estimator._P.T, atol=1e-10)
