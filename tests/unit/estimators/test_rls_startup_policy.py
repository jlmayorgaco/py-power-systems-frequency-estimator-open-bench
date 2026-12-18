"""Public startup behavior of the RLS estimator."""

from itertools import pairwise

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator

FS = 10_000.0


def _wave(frequency: float, count: int) -> np.ndarray:
    return np.cos(2 * np.pi * frequency * np.arange(count) / FS + 0.37)


def _run(estimator: RLSEstimator, signal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    outputs = [estimator.update(float(sample)) for sample in signal]
    return (
        np.array([output.frequency_hz for output in outputs]),
        np.array([output.valid for output in outputs]),
    )


def test_default_and_explicit_padded_startup() -> None:
    signal = _wave(60.0, 2200)
    default = RLSEstimator()
    padded = RLSEstimator(config={"startup_policy": "padded-v1"})
    assert default.structural_latency_samples() == 1000
    hz, valid = _run(default, signal)
    padded_hz, padded_valid = _run(padded, signal)
    np.testing.assert_array_equal(hz, padded_hz)
    np.testing.assert_array_equal(valid, padded_valid)
    assert np.flatnonzero(valid)[0] == 999
    assert hz[2106] == pytest.approx(40.250766, abs=1e-6)


@pytest.mark.parametrize("frequency", [60.0, 59.3])
def test_measured_startup_and_clean_frequency(frequency: float) -> None:
    estimator = RLSEstimator(config={"startup_policy": "measured-v1"})
    assert estimator.structural_latency_samples() == 1100
    hz, valid = _run(estimator, _wave(frequency, 2200))
    assert np.isfinite(hz).all()
    assert not valid[:1099].any()
    assert valid[1099:].all()
    assert np.all(hz[:149] == 60.0)
    assert hz[2106] == pytest.approx(frequency, abs=0.01)


def test_short_input_and_reset() -> None:
    config = {"startup_policy": "measured-v1"}
    estimator = RLSEstimator(config=config)
    signal = _wave(59.3, 1600)
    _, valid = _run(estimator, signal[:99])
    assert not valid.any()
    estimator.reset()
    actual_hz, actual_valid = _run(estimator, signal)
    expected_hz, expected_valid = _run(RLSEstimator(config=config), signal)
    np.testing.assert_array_equal(actual_hz, expected_hz)
    np.testing.assert_array_equal(actual_valid, expected_valid)


@pytest.mark.parametrize("decim,window", [(7, 3), (10, 5), (50, 20)])
def test_measured_latency_and_partition_invariance(decim: int, window: int) -> None:
    config = {"startup_policy": "measured-v1", "decim": decim, "win_smooth": window}
    estimator = RLSEstimator(config=config)
    latency = (window + 2) * decim
    assert estimator.structural_latency_samples() == latency
    signal = _wave(59.3, latency + 137)
    expected_hz, expected_valid = _run(RLSEstimator(config=config), signal)
    assert np.flatnonzero(expected_valid)[0] == latency - 1
    cuts = [0, 1, 6, 13, 51, latency - 1, len(signal)]
    cuts = sorted(set(cuts))
    chunks = [_run(estimator, signal[a:b]) for a, b in pairwise(cuts)]
    np.testing.assert_array_equal(np.concatenate([c[0] for c in chunks]), expected_hz)
    np.testing.assert_array_equal(
        np.concatenate([c[1] for c in chunks]),
        expected_valid,
    )


def test_unknown_startup_policy_is_rejected() -> None:
    with pytest.raises(ValueError):
        RLSEstimator(config={"startup_policy": "unknown"})


def test_prior_ages_on_both_decimated_observations_before_first_fit():
    est = RLSEstimator(config={"startup_policy": "measured-v1"})
    x = _wave(59.3, 150)
    initial = est._theta.copy()
    for i, z in enumerate(x):
        est.update(float(z))
        if i in (49, 99):
            ticks = (i + 1) // 50
            np.testing.assert_allclose(est._P, np.eye(2) * 100 / 0.99**ticks)
            np.testing.assert_array_equal(est._theta, initial)
            np.testing.assert_array_equal(list(est._y_sr), x[49 : i + 1 : 50])
            assert not est._f_buf
    assert len(est._f_buf) == 1
    assert not np.array_equal(est._theta, initial)
