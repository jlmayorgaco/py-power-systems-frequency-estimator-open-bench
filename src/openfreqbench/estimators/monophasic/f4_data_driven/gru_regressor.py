"""GRU over the ordered lag sequence with a fitted frequency readout."""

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


class GRURegressorEstimator(RandomFeatureEstimator):
    """GRU over the ordered lag sequence with a fitted frequency readout."""

    SPEC = learning_spec("GRU_Regressor", "O(NL + LH²)")
    ARCHITECTURE = "GRU"

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        h = cls.WIDTH
        return projection(rng, 1, 3 * h), projection(rng, h, 3 * h)

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        inputs, recurrent = weights
        h = cls.WIDTH
        state = np.zeros((len(lags), h))
        for sample in lags.T:
            x = sample[:, None] * inputs
            hidden = state @ recurrent
            gates = sigmoid(x[:, : 2 * h] + hidden[:, : 2 * h])
            reset, update = gates[:, :h], gates[:, h:]
            candidate = np.tanh(x[:, 2 * h :] + reset * hidden[:, 2 * h :])
            state = update * state + (1 - update) * candidate
        return state
