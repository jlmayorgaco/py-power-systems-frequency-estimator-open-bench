"""Causal controls for the opt-in Hilbert median preprocessing policy."""

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000


def read(estimator, signal):
    output = [estimator.update(float(x), k / FS) for k, x in enumerate(signal)]
    return np.array([x.frequency_hz for x in output]), np.array(
        [x.valid for x in output],
    )


def robust():
    return EstimatorRegistry.build("Hilbert_IF", {"robust_policy": "median5"})


def test_legacy_is_unchanged_and_policy_is_validated():
    t = np.arange(1800) / FS
    signal = np.sin(2 * np.pi * 57.375 * t + 0.37)
    default = EstimatorRegistry.build("Hilbert_IF")
    explicit = EstimatorRegistry.build("Hilbert_IF", {"robust_policy": "legacy"})
    assert default.latency_samples == 649
    for a, b in zip(read(default, signal), read(explicit, signal)):
        np.testing.assert_array_equal(a, b)
    with pytest.raises(ValueError, match="robust_policy"):
        EstimatorRegistry.build("Hilbert_IF", {"robust_policy": "unknown"})


@pytest.mark.parametrize("hz", [50.0, 57.375, 63.125])
def test_clean_and_secondary_component(hz):
    t = np.arange(2400) / FS
    estimator = robust()
    assert estimator.latency_samples == 653
    signal = np.sin(2 * np.pi * hz * t + 0.37)
    estimate, valid = read(estimator, signal)
    np.testing.assert_array_equal(valid, np.arange(len(t)) >= 653)
    assert np.max(np.abs(estimate[valid] - hz)) < 0.02
    estimator.reset()
    estimate, valid = read(estimator, signal + 0.2 * np.sin(2 * np.pi * 160 * t - 0.2))
    assert valid[653:].all()
    assert np.max(np.abs(estimate[valid] - hz)) < 0.1


def test_sparse_impulses_without_reference_input():
    t = np.arange(5000) / FS
    rng = np.random.default_rng(81723)
    signal = np.sin(2 * np.pi * 57.375 * t + 0.37)
    mask = rng.random(len(t)) < 0.05
    signal[mask] += rng.choice([-1.0, 1.0], mask.sum()) * rng.exponential(5, mask.sum())
    estimate, valid = read(robust(), signal)
    assert valid[653:].all()
    assert np.sqrt(np.mean((estimate[valid] - 57.375) ** 2)) < 0.3


def test_causality_reset_and_invalid_masks():
    estimator = robust()
    t = np.arange(2400) / FS
    signal = np.cos(2 * np.pi * 53 * t)
    changed = signal.copy()
    changed[1200:] = 0
    original, original_valid = read(estimator, signal)
    estimator.reset()
    estimate, valid = read(estimator, changed)
    np.testing.assert_array_equal(estimate[:1200], original[:1200])
    np.testing.assert_array_equal(valid[:1200], original_valid[:1200])
    assert not valid[-1]
    assert not estimator.update(float("nan")).valid
    estimate, valid = read(estimator, signal[:654])
    assert not valid[:-1].any() and valid[-1]
    assert abs(estimate[-1] - 53) < 0.02


@pytest.mark.parametrize("kind", ["silence", "dc", "isolated"])
def test_degenerate_inputs_are_invalid(kind):
    signal = np.zeros(1800)
    if kind == "dc":
        signal[:] = 1
    elif kind == "isolated":
        signal[900] = 1
    estimate, valid = read(robust(), signal)
    assert np.isfinite(estimate).all() and not valid.any()
