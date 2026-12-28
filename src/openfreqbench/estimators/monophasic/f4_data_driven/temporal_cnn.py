"""Temporal CNN with two width-three convolutions and global mean pooling."""

from __future__ import annotations

import numpy as np

from ._learning import Array, RandomFeatureEstimator, Weights, learning_spec, projection


def causal_conv(sequence: Array, kernel: Array, dilation: int = 1) -> Array:
    """Apply three taps with left zero padding along the lag axis."""
    current, past, earlier = np.split(kernel, 3, axis=0)
    result = sequence @ current
    result[:, dilation:] += sequence[:, :-dilation] @ past
    result[:, 2 * dilation :] += sequence[:, : -2 * dilation] @ earlier
    return np.asarray(result, dtype=np.float64)


class TemporalCNNEstimator(RandomFeatureEstimator):
    """Temporal CNN with two width-three convolutions and global mean pooling."""

    SPEC = learning_spec("TemporalCNN", "O(NL + LH²)")
    ARCHITECTURE = "TemporalCNN"
    DEPTH = 2

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        return projection(rng, 3, cls.WIDTH), projection(rng, 3 * cls.WIDTH, cls.WIDTH)

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        sequence = lags[:, :, None]
        for kernel in weights:
            sequence = np.tanh(causal_conv(sequence, kernel))
        return np.asarray(sequence.mean(axis=1), dtype=np.float64)
