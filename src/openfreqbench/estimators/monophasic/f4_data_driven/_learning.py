"""Causal random-feature regressors with a synthetic, model-specific ridge fit."""

from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, ClassVar

import numpy as np
from numpy.typing import NDArray

from openfreqbench.estimators.common.ml_base import BaseMLEstimator
from openfreqbench.estimators.common.ml_types import (
    DataProtocolSpec,
    ModelSpec,
    TrainingSpec,
)
from openfreqbench.estimators.common.types import EstimatorSpec, TuningParam, TuningSpec
from openfreqbench.estimators.monophasic._causal_window import CausalWindowEstimator

Array = NDArray[np.float64]
Weights = tuple[Array, ...]
N_LAGS = 16
N_TRAIN = 512
CORPUS_SEED = 197040
ENCODER_SEED = 197041
RIDGE = 1e-5


@dataclass(frozen=True)
class _Model:
    encoder: Weights
    readout: Array
    intercept: float


def learning_spec(name: str, complexity: str) -> EstimatorSpec:
    return EstimatorSpec(
        name=name,
        family="DataDriven",
        family_path="monophasic/f4_data_driven",
        complexity=complexity,
        latency_type="causal",
    )


def projection(rng: np.random.Generator, inputs: int, outputs: int) -> Array:
    """Fan-in scaling for a frozen dense layer."""
    return rng.normal(0.0, inputs**-0.5, (inputs, outputs))


def sigmoid(x: Array) -> Array:
    return np.asarray(0.5 + 0.5 * np.tanh(0.5 * x), dtype=np.float64)


def _correlations(frames: Array, stride: int) -> Array:
    """Symmetric autocorrelations on the same central support for every lag."""
    margin = stride * N_LAGS
    center = frames[:, margin:-margin]
    views = np.lib.stride_tricks.sliding_window_view(frames, center.shape[1], axis=1)
    dots: Array = np.einsum("bi,bji->bj", center, views[:, ::stride, :])
    energy = dots[:, N_LAGS : N_LAGS + 1]
    pairs = dots[:, N_LAGS + 1 :] + dots[:, N_LAGS - 1 :: -1]
    return np.asarray(pairs / np.maximum(2 * energy, 1e-12), dtype=np.float64)


class RandomFeatureEstimator(CausalWindowEstimator, BaseMLEstimator):
    """Use the same voltage preprocessing for calibration and streaming inference."""

    ARCHITECTURE: ClassVar[str]
    WIDTH: ClassVar[int] = 12
    DEPTH: ClassVar[int] = 1

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "window_size": 512, "hop_size": 128}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam("window_size", 512, "int", values=[256, 512, 1024]),
                TuningParam("hop_size", 128, "int", values=[64, 128, 256]),
            ],
        )

    @classmethod
    def model_spec(cls) -> ModelSpec:
        return ModelSpec(
            architecture=cls.ARCHITECTURE,
            input_features=1,
            sequence_length=N_LAGS,
            hidden_dim=cls.WIDTH,
            num_layers=cls.DEPTH,
            backend="numpy",
        )

    @classmethod
    def training_spec(cls) -> TrainingSpec:
        return TrainingSpec(
            dataset_name="synthetic_sine_40_80_hz_v1",
            n_train_scenarios=N_TRAIN,
            n_val_scenarios=0,
            batch_size=N_TRAIN,
            max_epochs=1,
            learning_rate=0.0,
            optimizer="ridge",
            loss="squared_error",
            lr_scheduler="none",
            early_stopping_patience=0,
            grad_clip_norm=0.0,
            seed=CORPUS_SEED,
            extra={
                "model_id": f"{cls.NAME}/random-features-v1",
                "license": "Apache-2.0",
                "encoder_seed": ENCODER_SEED,
                "fitted": "readout and intercept",
                "ridge": RIDGE,
            },
        )

    @classmethod
    def data_protocol_spec(cls) -> DataProtocolSpec:
        return DataProtocolSpec(
            normalization="peak scale, symmetric normalized autocorrelation",
            latency_samples=cls.default_config()["window_size"] - 1,
            requires_calibration=True,
        )

    @classmethod
    @abstractmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        """Generate the fixed parameters of the encoder."""

    @classmethod
    @abstractmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        """Map a batch of lag sequences to one feature vector per frame."""

    @classmethod
    def _features(cls, frames: Array, stride: int, weights: Weights) -> Array:
        lags = _correlations(frames, stride)
        encoded = cls._encode(lags, weights)
        return np.column_stack((lags[:, ::4], encoded))

    @classmethod
    @lru_cache(maxsize=32)
    def _calibrate(cls, fs: float, length: int, stride: int) -> _Model:
        """Fit once per architecture and input grid, independently of every trace."""
        rng = np.random.default_rng(CORPUS_SEED)
        hz = rng.uniform(cls.MIN_VALID_FREQ_HZ, cls.MAX_VALID_FREQ_HZ, N_TRAIN)
        phase = rng.uniform(0, 2 * np.pi, (N_TRAIN, 1))
        x = np.sin((2 * np.pi / fs) * hz[:, None] * np.arange(length) + phase)
        x /= np.max(np.abs(x), axis=1, keepdims=True)

        weights = cls._weights(np.random.default_rng(ENCODER_SEED))
        for weight in weights:
            if not np.isfinite(weight).all():
                raise ValueError(f"{cls.NAME} has nonfinite encoder parameters")
            weight.setflags(write=False)
        features = cls._features(x, stride, weights)
        mean = features.mean(axis=0)
        features -= mean
        gram = features.T @ features + RIDGE * np.eye(features.shape[1])
        readout = np.linalg.solve(gram, features.T @ (hz - hz.mean()))
        intercept = float(hz.mean() - mean @ readout)
        if not np.isfinite(readout).all() or not np.isfinite(intercept):
            raise ValueError(f"{cls.NAME} ridge calibration failed")
        readout.setflags(write=False)
        return _Model(weights, readout, intercept)

    def _configure(self) -> int:
        # nominal_hz only replaces the value delivered without an estimate.
        unknown = self._config.keys() - self.default_config().keys() - {"nominal_hz"}
        if unknown:
            raise ValueError(
                f"{self.NAME} has a fixed encoder. Unsupported parameters: {sorted(unknown)}",
            )
        length = self._integer("window_size", 256, 2048)
        self._integer("hop_size", 1, length)
        if not 500 <= self._fs <= 20_000:
            raise ValueError("fs must be between 500 and 20000 Hz for this calibration")
        self._stride = min(length // (4 * N_LAGS), max(1, round(self._fs / 1250)))
        self._model = self._calibrate(self._fs, length, self._stride)
        return length

    def _estimate(self, frame: Array) -> float:
        model = self._model
        margin = self._stride * N_LAGS
        if np.ptp(frame[margin:-margin]) <= 1e-12:
            return float("nan")
        features = self._features(frame[None, :], self._stride, model.encoder)
        hz = float(features[0] @ model.readout + model.intercept)
        # Allow 20 mHz of regression error at the endpoints. Larger excursions
        # pass through to the window's invalid-output guard.
        low, high = self.MIN_VALID_FREQ_HZ, self.MAX_VALID_FREQ_HZ
        if low - 0.02 <= hz <= high + 0.02:
            return min(high, max(low, hz))
        return hz
