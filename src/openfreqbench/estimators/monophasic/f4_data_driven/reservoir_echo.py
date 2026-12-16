"""Echo state network with a contractive tanh reservoir."""

from __future__ import annotations

import numpy as np

from ._learning import Array, RandomFeatureEstimator, Weights, learning_spec, projection


class ReservoirEchoStateEstimator(RandomFeatureEstimator):
    """Echo state network with a contractive tanh reservoir."""

    SPEC = learning_spec("EchoState_Reservoir", "O(NL + LH²)")
    ARCHITECTURE = "EchoState"

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        inputs = projection(rng, 1, cls.WIDTH)
        recurrent = projection(rng, cls.WIDTH, cls.WIDTH)
        recurrent *= 0.9 / np.linalg.norm(recurrent, ord=2)
        return inputs, recurrent

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        inputs, recurrent = weights
        state = np.zeros((len(lags), cls.WIDTH))
        for sample in lags.T:
            state = np.tanh(sample[:, None] * inputs + state @ recurrent)
        return state
