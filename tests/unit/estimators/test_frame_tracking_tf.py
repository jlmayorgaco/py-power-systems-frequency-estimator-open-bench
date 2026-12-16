"""Synthetic acceptance checks for the Taylor-Fourier frame estimator."""

import time

import numpy as np
from numpy.typing import NDArray
import pytest

from openfreqbench.estimators.frame_tracking import FrameTrackingEstimate
from openfreqbench.estimators.frame_tracking_tf import TaylorFourierFrameEstimator


def _frames(
    signal: NDArray[np.float64],
    fs_hz: float,
    estimator: TaylorFourierFrameEstimator,
) -> list[FrameTrackingEstimate]:
    return [
        frame
        for frame in (
            estimator.update(float(value), float(index / fs_hz))
            for index, value in enumerate(signal)
        )
        if frame is not None and frame.valid
    ]


@pytest.mark.parametrize("order", [0, 1, 2, 3])
def test_configurable_taylor_order_is_supported(order: int) -> None:
    estimator = TaylorFourierFrameEstimator(fs_hz=10_000.0, order=order)
    assert estimator.order == order


def test_step_post_event_frequency_error_is_below_one_millihertz() -> None:
    fs_hz = 10_000.0
    times = np.arange(15_000, dtype=float) / fs_hz
    event_s = 0.7
    phase = 2.0 * np.pi * (60.0 * times + np.maximum(times - event_s, 0.0))
    signal = np.sin(phase) + 0.12 * np.sin(5.0 * phase)
    estimator = TaylorFourierFrameEstimator(
        fs_hz=fs_hz,
        window_s=0.03,
        order=3,
        harmonics=(5,),
    )
    scored = [
        frame
        for frame in _frames(signal, fs_hz, estimator)
        if frame.support_start_s > event_s + 0.05
    ]
    assert scored
    assert all(frame.frequency_hz is not None for frame in scored)
    errors = [
        frame.frequency_hz - 61.0 for frame in scored if frame.frequency_hz is not None
    ]
    assert np.sqrt(np.mean(np.asarray(errors) ** 2)) < 1e-3


def test_chirp_ramp_frequency_and_rocof_errors_are_below_one_millihertz() -> None:
    fs_hz = 10_000.0
    times = np.arange(20_000, dtype=float) / fs_hz
    rocof_hz_s = 0.5
    phase = 2.0 * np.pi * (60.0 * times + 0.5 * rocof_hz_s * times**2)
    signal = np.sin(phase) + 0.08 * np.sin(3.0 * phase)
    estimator = TaylorFourierFrameEstimator(
        fs_hz=fs_hz,
        window_s=0.03,
        order=3,
        harmonics=(3,),
    )
    scored = [
        frame
        for frame in _frames(signal, fs_hz, estimator)
        if frame.represented_time_s > 0.6
    ]
    assert all(
        frame.frequency_hz is not None and frame.rocof_hz_s is not None
        for frame in scored
    )
    expected_frequency = 60.0 + rocof_hz_s * np.asarray(
        [frame.represented_time_s for frame in scored],
        dtype=float,
    )
    frequency_errors = (
        np.asarray(
            [frame.frequency_hz for frame in scored if frame.frequency_hz is not None],
        )
        - expected_frequency
    )
    rocof_errors = np.asarray(
        [
            frame.rocof_hz_s - rocof_hz_s
            for frame in scored
            if frame.rocof_hz_s is not None
        ],
    )
    assert np.sqrt(np.mean(frequency_errors**2)) < 1e-3
    assert np.sqrt(np.mean(rocof_errors**2)) < 5e-3


def test_frame_computation_is_under_two_milliseconds_per_frame() -> None:
    fs_hz = 10_000.0
    times = np.arange(30_000, dtype=float) / fs_hz
    signal = np.sin(2.0 * np.pi * 60.0 * times)
    estimator = TaylorFourierFrameEstimator(fs_hz=fs_hz, order=2)
    start = time.perf_counter()
    frames = _frames(signal, fs_hz, estimator)
    elapsed_s = time.perf_counter() - start
    assert len(frames) > 10
    assert elapsed_s / len(frames) < 0.002


def test_invalid_order_and_aliasing_harmonics_are_rejected() -> None:
    with pytest.raises(ValueError, match="order"):
        TaylorFourierFrameEstimator(fs_hz=10_000.0, order=4)
    with pytest.raises(ValueError, match="Nyquist"):
        TaylorFourierFrameEstimator(fs_hz=1_000.0, harmonics=(9,))
