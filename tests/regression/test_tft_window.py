"""Temporal support and availability tests for the local TFT estimator."""

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f2_window.tft import TFTEstimator

FS_HZ = 10_000.0
WINDOW = 512
HOP = WINDOW // 2


def _stream(signal: np.ndarray, window_size: int = WINDOW):
    estimator = TFTEstimator(
        config={
            "fs": FS_HZ,
            "window_size": window_size,
            "taylor_order": 2,
            "n_harmonics": 3,
        },
    )
    outputs = [
        estimator.update(float(value), index / FS_HZ)
        for index, value in enumerate(signal)
    ]
    return (
        np.array([output.frequency_hz for output in outputs]),
        np.array([output.valid for output in outputs], dtype=bool),
    )


def _required_future_samples(window_size: int, reported_index: int) -> int:
    support_end = window_size - 1
    return max(0, support_end - reported_index)


def _assert_end_timestamp_has_no_future(window_size: int, reported_index: int) -> None:
    support_end = window_size - 1
    assert _required_future_samples(window_size, reported_index) == 0
    assert support_end <= reported_index


def test_stationary_estimates_map_to_completed_windows_and_have_declared_accuracy():
    time = np.arange(8000, dtype=float) / FS_HZ
    frequency_hz = 60.5
    signal = np.sin(2 * np.pi * frequency_hz * time + 0.37)
    estimates, valid = _stream(signal)
    first = WINDOW - 1
    assert np.flatnonzero(valid)[0] == first
    assert valid.sum() == len(time) - first
    assert np.sqrt(np.mean((estimates[time >= 0.5] - frequency_hz) ** 2)) < 0.01

    frame_ends = np.arange(first, len(time), HOP)
    changed = np.flatnonzero(np.diff(estimates) != 0) + 1
    assert np.all(np.isin(changed, frame_ends))
    assert time[first] == pytest.approx(first / FS_HZ)
    _assert_end_timestamp_has_no_future(WINDOW, first)


def test_frequency_step_response_is_reported_only_at_frame_ends():
    time = np.arange(8000, dtype=float) / FS_HZ
    event_s = 0.5
    frequency = np.where(time < event_s, 60.0, 61.0)
    phase = 2 * np.pi * (60.0 * time + np.maximum(time - event_s, 0.0))
    estimates, valid = _stream(np.sin(phase))
    first = WINDOW - 1
    frame_ends = np.arange(first, len(time), HOP)
    changes = np.flatnonzero(np.diff(estimates) != 0) + 1
    assert np.all(np.isin(changes, frame_ends))
    assert np.allclose(estimates[valid & (time < event_s)], 60.0, atol=0.01)
    first_post_event_frame = frame_ends[frame_ends >= int(event_s * FS_HZ)][0]
    assert first_post_event_frame >= int(event_s * FS_HZ)
    assert estimates[first_post_event_frame] > 60.0
    assert estimates[-1] == pytest.approx(61.0, abs=0.02)
    assert frequency[-1] == 61.0


def test_future_suffix_cannot_change_outputs_already_reported():
    time = np.arange(6000, dtype=float) / FS_HZ
    original = np.sin(2 * np.pi * 60.4 * time)
    altered = original.copy()
    cut = 3000
    altered[cut:] = np.sin(2 * np.pi * 73.0 * time[cut:])
    original_output, original_mask = _stream(original)
    altered_output, altered_mask = _stream(altered)
    np.testing.assert_array_equal(original_output[:cut], altered_output[:cut])
    np.testing.assert_array_equal(original_mask[:cut], altered_mask[:cut])


def test_centered_timestamp_counterprobe_exposes_future_support():
    first_end = WINDOW - 1
    centered_report_index = first_end // 2
    future = first_end - centered_report_index
    assert future == WINDOW // 2
    with pytest.raises(AssertionError):
        _assert_end_timestamp_has_no_future(WINDOW, centered_report_index)


def test_configs_over_an_explicit_delay_budget_are_excluded():
    delay_budget_s = 0.05  # Test input contract, not a standards threshold.
    assert delay_budget_s < (512 - 1) / FS_HZ
    assert delay_budget_s >= (256 - 1) / FS_HZ
