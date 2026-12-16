"""Encoder-only Transformer with two attention heads and mean pooling."""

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


def _layer_norm(x: Array) -> Array:
    centered = x - x.mean(axis=-1, keepdims=True)
    scale = np.sqrt((centered**2).mean(axis=-1, keepdims=True) + 1e-5)
    return np.asarray(centered / scale, dtype=np.float64)


class TransformerRegressorEstimator(RandomFeatureEstimator):
    """Encoder-only Transformer with two attention heads and mean pooling."""

    SPEC = learning_spec("Transformer_Freq", "O(NL + L²H + LH²)")
    ARCHITECTURE = "Transformer"

    @classmethod
    def _weights(cls, rng: np.random.Generator) -> Weights:
        h = cls.WIDTH
        return (
            projection(rng, 1, h),
            projection(rng, N_LAGS, h),
            projection(rng, h, 3 * h),
            projection(rng, h, h),
            projection(rng, h, 2 * h),
            projection(rng, 2 * h, h),
        )

    @classmethod
    def _encode(cls, lags: Array, weights: Weights) -> Array:
        inputs, positions, qkv, output, expand, contract = weights
        tokens = lags[:, :, None] * inputs + positions
        head_dim = cls.WIDTH // 2
        heads = (tokens @ qkv).reshape(len(lags), N_LAGS, 3, 2, head_dim)
        query, key, value = heads.transpose(2, 0, 3, 1, 4)
        logits = query @ key.swapaxes(-1, -2) / np.sqrt(head_dim)
        attention = np.exp(logits - logits.max(axis=-1, keepdims=True))
        attention /= attention.sum(axis=-1, keepdims=True)
        context = (attention @ value).swapaxes(1, 2).reshape(tokens.shape)
        hidden = _layer_norm(tokens + context @ output)
        hidden = _layer_norm(hidden + np.tanh(hidden @ expand) @ contract)
        return np.asarray(hidden.mean(axis=1), dtype=np.float64)
