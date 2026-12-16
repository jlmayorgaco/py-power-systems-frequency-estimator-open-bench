"""Block-boundary, availability, and causality tests for the local IpDFT."""

from itertools import pairwise

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f2_window.ipdft import IpDFTEstimator

FS_HZ = 10_000.0
WINDOW = 512
HOP = WINDOW // 2


def _signal(n: int = 8000) -> np.ndarray:
    time = np.arange(n, dtype=float) / FS_HZ
    return np.sin(2 * np.pi * 60.5 * time)


def _assert_first_valid_at(mask: np.ndarray, expected_index: int) -> None:
    valid = np.flatnonzero(mask)
    assert valid.size
    assert int(valid[0]) == expected_index


def test_first_estimate_is_valid_at_window_end_and_then_holds_on_hop_grid():
    signal = _signal()
    estimator = IpDFTEstimator(config={"fs": FS_HZ, "window_size": WINDOW})
    estimates, valid = estimator.run_with_mask(signal)
    time = np.arange(signal.size) / FS_HZ
    _assert_first_valid_at(valid, WINDOW - 1)
    assert time[np.flatnonzero(valid)[0]] == pytest.approx((WINDOW - 1) / FS_HZ)
    assert not np.any(valid[: WINDOW - 1])
    assert np.all(valid[WINDOW - 1 :])

    changed = np.flatnonzero(np.diff(estimates) != 0) + 1
    assert np.all((changed - (WINDOW - 1)) % HOP == 0)


@pytest.mark.parametrize("cuts", [[1, 137, 512, 1025], [300, 701, 2048, 4097]])
def test_stream_results_are_invariant_to_input_partitions(cuts):
    signal = _signal()
    whole = IpDFTEstimator(config={"fs": FS_HZ, "window_size": WINDOW})
    expected_estimate, expected_valid = whole.run_with_mask(signal)

    streamed = IpDFTEstimator(config={"fs": FS_HZ, "window_size": WINDOW})
    outputs = []
    boundaries = sorted(set([0, *cuts, len(signal)]))
    for start, stop in pairwise(boundaries):
        for index in range(start, stop):
            outputs.append(
                streamed.update(float(signal[index]), timestamp=index / FS_HZ),
            )
    actual_estimate = np.array([item.frequency_hz for item in outputs])
    actual_valid = np.array([item.valid for item in outputs], dtype=bool)
    np.testing.assert_array_equal(actual_estimate, expected_estimate)
    np.testing.assert_array_equal(actual_valid, expected_valid)


def test_future_samples_cannot_change_past_outputs():
    baseline = _signal()
    altered_future = baseline.copy()
    cut = 3000
    altered_future[cut:] *= -1.0
    estimator = IpDFTEstimator(config={"fs": FS_HZ, "window_size": WINDOW})
    base_estimate, base_valid = estimator.run_with_mask(baseline)
    future_estimate, future_valid = estimator.run_with_mask(altered_future)
    np.testing.assert_array_equal(base_estimate[:cut], future_estimate[:cut])
    np.testing.assert_array_equal(base_valid[:cut], future_valid[:cut])


def test_counterprobe_detects_an_early_timestamp_or_mask():
    _, valid = IpDFTEstimator(
        config={"fs": FS_HZ, "window_size": WINDOW},
    ).run_with_mask(_signal())
    _assert_first_valid_at(valid, WINDOW - 1)
    incorrectly_early = valid.copy()
    incorrectly_early[WINDOW - 2] = True
    with pytest.raises(AssertionError):
        _assert_first_valid_at(incorrectly_early, WINDOW - 1)


def test_scalar_update_does_not_publish_startup_fill_as_valid():
    estimator = IpDFTEstimator(config={"fs": FS_HZ, "window_size": WINDOW})
    first = [estimator.update(float(value)) for value in _signal(WINDOW - 1)]
    assert not any(item.valid for item in first)
    assert all(item.frequency_hz == IpDFTEstimator.NOMINAL_FREQ_HZ for item in first)
