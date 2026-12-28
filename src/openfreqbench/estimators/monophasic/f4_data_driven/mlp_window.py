"""Two hidden tanh layers applied to a whole lag vector."""

from __future__ import annotations

import numpy as np

from ._learning import (
    N_LAGS,
    Array,
    RandomFeatureEstimator,
    Weights,
    learning_spec,
    projection,
)


class MLPWindowRegressorEstimator(RandomFeatureEstimator):
    """Two hidden tanh layers applied to a whole lag vector."""

    SPEC = learning_spec("MLP_Window", "O(NL + LH + H²)")
    ARCHITECTURE = "MLP"
    DEPTH = 2

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        return projection(rng, N_LAGS, cls.WIDTH), projection(rng, cls.WIDTH, cls.WIDTH)

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        first, second = weights
        return np.asarray(np.tanh(np.tanh(lags @ first) @ second), dtype=np.float64)
