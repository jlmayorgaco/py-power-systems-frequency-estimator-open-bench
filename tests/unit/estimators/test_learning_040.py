"""Causality and independent holdout checks for the eight random-feature models."""

from __future__ import annotations

from time import perf_counter

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f4_data_driven._learning import (
    CORPUS_SEED,
    ENCODER_SEED,
    RandomFeatureEstimator,
)
from openfreqbench.estimators.monophasic.f4_data_driven.mlp_window import (
    MLPWindowRegressorEstimator,
)
from openfreqbench.estimators.registry import EstimatorRegistry

NAMES = (
    "GRU_Regressor",
    "LSTM_Regressor",
    "BiLSTM_Regressor",
    "EchoState_Reservoir",
    "TemporalCNN",
    "TCN_Freq",
    "MLP_Window",
    "Transformer_Freq",
)
FS = 10_000
WINDOW = 512
HOP = 128
HOLDOUT_SEED = 197042


def _waves():
    rng = np.random.default_rng(HOLDOUT_SEED)
    hz = rng.uniform(40.0, 80.0, 64)
    phase = rng.uniform(-np.pi, np.pi, (len(hz), 1))
    amplitude = rng.uniform(0.2, 1.8, (len(hz), 1))
    x = np.sin(2 * np.pi * hz[:, None] * np.arange(WINDOW) / FS + phase)
    noise = rng.normal(size=x.shape) / np.sqrt(2 * 10**3)
    return hz, amplitude * x, amplitude * (x + noise)


@pytest.mark.parametrize("name", NAMES)
def test_holdout(name):
    """Print the timing and prediction summaries used in learning-040.md."""
    assert HOLDOUT_SEED not in {CORPUS_SEED, ENCODER_SEED}
    hz, clean, noisy = _waves()
    estimator = EstimatorRegistry.build(name)
    for kind, batch, tolerance in (("clean", clean, 0.02), ("30dB", noisy, 0.2)):
        predictions = []
        start = perf_counter()
        for frame in batch:
            estimator.reset()
            for n, voltage in enumerate(frame):
                result = estimator.update(float(voltage), n / FS)
            assert result.is_valid
            predictions.append(result.frequency_hz)
        elapsed_ms = (perf_counter() - start) * 1000
        errors = np.array(predictions) - hz
        print(
            f"{name} {kind} {min(predictions):.5f} {max(predictions):.5f} "
            f"{np.mean(errors):.6f} {np.sqrt(np.mean(errors**2)):.6f} "
            f"{np.max(np.abs(errors)):.6f} {elapsed_ms:.2f} ms",
        )
        assert np.max(np.abs(errors)) < tolerance


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("hz", [40.0, 49.25, 68.75, 80.0])
def test_warmup_and_off_nominal_discrimination(name, hz):
    estimator = EstimatorRegistry.build(name)
    assert estimator.structural_latency_samples() == WINDOW - 1
    voltage = 0.7 * np.cos(2 * np.pi * hz * np.arange(WINDOW + HOP) / FS + 0.29)
    results = [estimator.update(float(v), n / FS) for n, v in enumerate(voltage)]
    assert all(r.is_finite for r in results)
    assert all(not r.valid for r in results[: WINDOW - 1])
    assert all(r.is_valid for r in results[WINDOW - 1 :])
    assert results[WINDOW - 1].frequency_hz == pytest.approx(hz, abs=0.02)
    assert results[-1].frequency_hz == pytest.approx(hz, abs=0.02)


@pytest.mark.parametrize("name", NAMES)
def test_frame_hold_prefix_and_reset(name):
    estimator = EstimatorRegistry.build(name)
    first = np.sin(2 * np.pi * 53.7 * np.arange(WINDOW) / FS)
    second = np.sin(2 * np.pi * 66.3 * np.arange(WINDOW) / FS)
    trace = np.concatenate((first, second))
    expected = estimator.run(trace)
    np.testing.assert_array_equal(expected[:WINDOW], estimator.run(first))
    np.testing.assert_array_equal(
        expected[:WINDOW],
        estimator.run(np.concatenate((first, -first)))[:WINDOW],
    )
    assert np.all(expected[WINDOW : WINDOW + HOP - 1] == expected[WINDOW - 1])
    assert expected[-1] == pytest.approx(66.3, abs=0.02)
    estimator.reset()
    actual = [estimator.update(float(v)).frequency_hz for v in trace]
    np.testing.assert_array_equal(actual, expected)


@pytest.mark.parametrize("name", NAMES)
def test_invalid_frame_and_reacquisition(name):
    estimator = EstimatorRegistry.build(name)
    tone = np.cos(2 * np.pi * 57.3 * np.arange(WINDOW) / FS)
    assert all(not estimator.update(0.0).valid for _ in range(WINDOW + HOP))
    for bad_value, bad_time in [(np.nan, 0.0), (np.inf, 0.0), (1.0, np.nan)]:
        assert not estimator.update(bad_value, bad_time).valid
        assert all(not estimator.update(float(v)).valid for v in tone[:-1])
        result = estimator.update(float(tone[-1]))
        assert result.is_valid and result.frequency_hz == pytest.approx(57.3, abs=0.02)
    for _ in range(WINDOW):
        result = estimator.update(1.0)
    assert not result.valid and result.is_finite


@pytest.mark.parametrize("name", NAMES)
def test_frozen_encoder_contributes_to_fit(name):
    estimator = EstimatorRegistry.build(name)
    assert isinstance(estimator, RandomFeatureEstimator)
    model = estimator._model
    assert not model.readout.flags.writeable
    assert all(not weight.flags.writeable for weight in model.encoder)
    _, clean, _ = _waves()
    features = estimator._features(clean, estimator._stride, model.encoder)
    # Separating the four direct lags from the network measures its actual
    # contribution to frequency variation across the held-out batch.
    contribution = features[:, 4:] @ model.readout[4:]
    assert np.ptp(contribution) > 0.01
    estimator.reset()
    assert estimator._model is model
    estimator.reconfigure({"hop_size": 64})
    assert estimator._model is model
    estimator.reconfigure({"window_size": 256})
    assert estimator._model is not model
    assert estimator.structural_latency_samples() == 255


@pytest.mark.parametrize("name", NAMES)
def test_recalibration_is_reproducible(name):
    estimator = EstimatorRegistry.build(name)
    assert isinstance(estimator, RandomFeatureEstimator)
    model = estimator._model
    estimator._calibrate.cache_clear()
    estimator.reset()
    assert estimator._model is not model
    np.testing.assert_allclose(
        estimator._model.readout,
        model.readout,
        rtol=1e-8,
        atol=1e-9,
    )
    assert estimator._model.intercept == pytest.approx(model.intercept, abs=1e-8)


@pytest.mark.parametrize(
    "config",
    [
        {"window_size": 0},
        {"window_size": 512.5},
        {"hop_size": False},
        {"hop_size": 513},
        {"fs": np.inf},
        {"fs": 400},
        {"hidden_dim": -1},
        {"weights": [np.nan]},
        {"pretrained_path": "unknown.pkl"},
    ],
)
def test_bad_configuration_rejected(config):
    with pytest.raises(ValueError):
        EstimatorRegistry.build("GRU_Regressor", config)


def test_nonfinite_generated_weights_rejected():
    class CorruptMLP(MLPWindowRegressorEstimator):
        @classmethod
        def _weights(cls, rng):
            return (np.full((16, 12), np.nan), np.eye(12))

    with pytest.raises(ValueError, match="nonfinite encoder"):
        CorruptMLP()
