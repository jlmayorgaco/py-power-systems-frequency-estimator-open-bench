"""LSTM over the ordered lag sequence with a fitted frequency readout."""

from __future__ import annotations

import numpy as np

from ._learning import (
    Array,
    RandomFeatureEstimator,
    Weights,
    learning_spec,
    projection,
    sigmoid,
)


class LSTMRegressorEstimator(RandomFeatureEstimator):
    """LSTM over the ordered lag sequence with a fitted frequency readout."""

    SPEC = learning_spec("LSTM_Regressor", "O(NL + LH²)")
    ARCHITECTURE = "LSTM"

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        return projection(rng, 1, 4 * cls.WIDTH), projection(
            rng,
            cls.WIDTH,
            4 * cls.WIDTH,
        )

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        inputs, recurrent = weights
        h = cls.WIDTH
        state = np.zeros((len(lags), h))
        memory = np.zeros_like(state)
        for sample in lags.T:
            projected = sample[:, None] * inputs + state @ recurrent
            gates = sigmoid(projected[:, : 3 * h])
            write, forget, output = gates[:, :h], gates[:, h : 2 * h], gates[:, 2 * h :]
            memory = forget * memory + write * np.tanh(projected[:, 3 * h :])
            state = output * np.tanh(memory)
        return state
