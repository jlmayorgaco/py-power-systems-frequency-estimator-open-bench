"""Residual temporal convolutional network with exponentially dilated taps."""

from __future__ import annotations

import numpy as np

from ._learning import Array, RandomFeatureEstimator, Weights, learning_spec, projection
from .temporal_cnn import causal_conv


class TCNFrequencyEstimator(RandomFeatureEstimator):
    """Residual temporal convolutional network with exponentially dilated taps."""

    SPEC = learning_spec("TCN_Freq", "O(NL + LH²)")
    ARCHITECTURE = "TCN"
    DEPTH = 4

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        kernels = tuple(
            projection(rng, 3 * cls.WIDTH, cls.WIDTH) for _ in range(cls.DEPTH)
        )
        return (projection(rng, 1, cls.WIDTH), *kernels)

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        sequence = lags[:, :, None] * weights[0]
        for level, kernel in enumerate(weights[1:]):
            sequence = sequence + np.tanh(causal_conv(sequence, kernel, 2**level))
        return sequence[:, -1]
