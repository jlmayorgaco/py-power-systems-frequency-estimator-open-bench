"""M30 dwell confirmation, reset behavior, and right-censoring checks."""

import numpy as np
import pytest

from openfreqbench.metrics.settling import measure_m30_settling


def _trace(
    stop_s: float = 0.05,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    time = np.arange(round(stop_s * 1_000) + 1, dtype=float) / 1_000
    reference = np.full(time.shape, 60.0)
    estimate = np.full(time.shape, 60.1)
    valid = np.ones(time.shape, dtype=bool)
    return time, estimate, reference, valid


def test_m30_confirms_at_twenty_milliseconds_after_ten_ms_dwell() -> None:
    time, estimate, reference, valid = _trace()
    estimate[20:] = 60.02

    result = measure_m30_settling(time, estimate, reference, valid, event_s=0.0)

    assert result.settled
    assert not result.censored
    assert result.settling_time_s == pytest.approx(0.020)
    assert result.hold_samples == 10
    assert result.reason == "confirmed"


def test_out_of_band_sample_restarts_the_dwell_search() -> None:
    time, estimate, reference, valid = _trace()
    estimate[20:25] = 60.0
    estimate[25] = 60.1
    estimate[27:] = 60.0

    result = measure_m30_settling(time, estimate, reference, valid, event_s=0.0)

    assert result.settled
    assert result.settling_time_s == pytest.approx(0.027)


def test_invalid_sample_breaks_dwell_and_short_tail_is_censored() -> None:
    time, estimate, reference, valid = _trace(stop_s=0.025)
    estimate[20:] = 60.0
    valid[23] = False

    result = measure_m30_settling(time, estimate, reference, valid, event_s=0.0)

    assert not result.settled
    assert result.censored
    assert result.settling_time_s is None
    assert result.observation_horizon_s == pytest.approx(0.025)
    assert result.valid_samples_after_event == 25
    assert result.invalid_samples_after_event == 1
    assert result.reason == "not_settled_before_horizon"


def test_mismatched_and_irregular_inputs_are_rejected() -> None:
    time, estimate, reference, valid = _trace()
    with pytest.raises(ValueError, match="matching shapes"):
        measure_m30_settling(time, estimate[:-1], reference, valid, event_s=0.0)
    time[4] += 0.0001
    with pytest.raises(ValueError, match="regular sample grid"):
        measure_m30_settling(time, estimate, reference, valid, event_s=0.0)
