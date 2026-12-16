"""Bidirectional LSTM restricted to the current complete voltage frame."""

from __future__ import annotations

import numpy as np

from ._learning import Array, Weights, learning_spec
from .lstm_regressor import LSTMRegressorEstimator


class BiLSTMRegressorEstimator(LSTMRegressorEstimator):
    """Concatenate two independent LSTM states at the same publication time."""

    SPEC = learning_spec("BiLSTM_Regressor", "O(NL + LH²)")
    ARCHITECTURE = "BiLSTM"

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        return super()._weights(rng) + super()._weights(rng)

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        forward = super()._encode(lags, weights[:2])
        backward = super()._encode(lags[:, ::-1], weights[2:])
        return np.column_stack((forward, backward))
