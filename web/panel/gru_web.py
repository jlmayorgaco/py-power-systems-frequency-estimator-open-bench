"""Strict NumPy inference for a locally converted exploratory PI-GRU artifact."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

CHECKPOINT_SHA256 = "6815926fc2f9e0aaec99ae7439cfb139022a478961224234bdd3d8dfc6fcc100"
ARTIFACT_SHA256 = "e30aa02d8519d55c899a18f49d161b99dbe55b738a4c332cc7ba238d15decd43"
SCHEMA = "ofb-pi-gru-numeric-v1"


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _expected_shapes() -> dict[str, tuple[int, ...]]:
    return {
        "conv.0.weight": (32, 1, 5),
        "conv.0.bias": (32,),
        "conv.2.weight": (32,),
        "conv.2.bias": (32,),
        "conv.2.running_mean": (32,),
        "conv.2.running_var": (32,),
        "gru.weight_ih_l0": (384, 32),
        "gru.weight_hh_l0": (384, 128),
        "gru.bias_ih_l0": (384,),
        "gru.bias_hh_l0": (384,),
        "gru.weight_ih_l1": (384, 128),
        "gru.weight_hh_l1": (384, 128),
        "gru.bias_ih_l1": (384,),
        "gru.bias_hh_l1": (384,),
        "attn.attention.0.weight": (64, 128),
        "attn.attention.0.bias": (64,),
        "attn.attention.2.weight": (1, 64),
        "attn.attention.2.bias": (1,),
        "fc_freq.0.weight": (64, 128),
        "fc_freq.0.bias": (64,),
        "fc_freq.2.weight": (1, 64),
        "fc_freq.2.bias": (1,),
    }


def load_model(path: str | Path = "/tmp/pi-gru.npz") -> dict[str, np.ndarray]:
    """Load only the exact pinned, deterministic numeric artifact; pickle is disabled."""
    path = Path(path)
    if path.stat().st_size > 1_000_000:
        raise ValueError("PI-GRU numeric artifact exceeds size limit")
    raw = path.read_bytes()
    if _digest(raw) != ARTIFACT_SHA256:
        raise ValueError("PI-GRU numeric artifact digest mismatch")
    with np.load(path, allow_pickle=False) as source:
        expected = _expected_shapes()
        if set(source.files) != set(expected) | {"metadata"}:
            raise ValueError("Unexpected PI-GRU numeric artifact keys")
        try:
            metadata = json.loads(source["metadata"].tobytes().decode("utf-8"))
        except Exception as exc:
            raise ValueError("Invalid PI-GRU numeric metadata") from exc
        if (
            metadata.get("schema") != SCHEMA
            or metadata.get("checkpoint_sha256") != CHECKPOINT_SHA256
        ):
            raise ValueError("PI-GRU source identity mismatch")
        if set(metadata.get("tensors", {})) != set(expected):
            raise ValueError("PI-GRU tensor inventory mismatch")
        params = {}
        for key, shape in expected.items():
            array = np.asarray(source[key])
            digest = _digest(np.ascontiguousarray(array, dtype="<f4").tobytes())
            description = metadata["tensors"][key]
            if (
                array.dtype != np.dtype("<f4")
                or array.shape != shape
                or not np.isfinite(array).all()
                or array.nbytes > 1_000_000
                or description
                != {"dtype": "<f4", "sha256": digest, "shape": list(shape)}
            ):
                raise ValueError(f"Invalid PI-GRU tensor: {key}")
            params[key] = array
    return params


def _gelu(x: np.ndarray) -> np.ndarray:
    erf = np.fromiter(
        (math.erf(float(v) / math.sqrt(2.0)) for v in x.flat),
        dtype=np.float64,
        count=x.size,
    ).reshape(x.shape)
    return (0.5 * x * (1.0 + erf)).astype(np.float32)


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return (1.0 / (1.0 + np.exp(-x))).astype(np.float32)


def _linear(x, p, stem):
    return (p[f"{stem}.weight"] @ x + p[f"{stem}.bias"]).astype(np.float32)


def _window(p: dict[str, np.ndarray], values: np.ndarray) -> float:
    # Conv1d(1,32,k=5,pad=2), GELU, eval BatchNorm.
    padded = np.pad(values.astype(np.float32), (2, 2))
    conv = np.empty((32, 100), dtype=np.float32)
    kernel = p["conv.0.weight"][:, 0, :]
    for t in range(100):
        conv[:, t] = kernel @ padded[t : t + 5] + p["conv.0.bias"]
    conv = _gelu(conv)
    bn = p["conv.2.weight"] / np.sqrt(np.float32(1e-5) + p["conv.2.running_var"])
    feat = (
        (conv - p["conv.2.running_mean"][:, None]) * bn[:, None]
        + p["conv.2.bias"][:, None]
    ).T.astype(np.float32)
    # PyTorch GRU gate order is reset, update, new. Layers are unidirectional.
    for layer in range(2):
        wi, wh = p[f"gru.weight_ih_l{layer}"], p[f"gru.weight_hh_l{layer}"]
        bi, bh = p[f"gru.bias_ih_l{layer}"], p[f"gru.bias_hh_l{layer}"]
        hidden = np.zeros(128, dtype=np.float32)
        output = np.empty((100, 128), dtype=np.float32)
        for t, x in enumerate(feat):
            gi = wi @ x + bi
            gh = wh @ hidden + bh
            ir, iz, inn = np.split(gi, 3)
            hr, hz, hn = np.split(gh, 3)
            reset = _sigmoid(ir + hr)
            update = _sigmoid(iz + hz)
            candidate = np.tanh(inn + reset * hn).astype(np.float32)
            hidden = (candidate + update * (hidden - candidate)).astype(np.float32)
            output[t] = hidden
        feat = output
    scores = np.tanh(feat @ p["attn.attention.0.weight"].T + p["attn.attention.0.bias"])
    scores = scores @ p["attn.attention.2.weight"].T + p["attn.attention.2.bias"]
    scores -= np.max(scores)
    weights = np.exp(scores)
    weights /= np.sum(weights)
    context = np.sum(weights * feat, axis=0, dtype=np.float32)
    hidden = _gelu(_linear(context, p, "fc_freq.0"))
    return float(_linear(hidden, p, "fc_freq.2")[0] + np.float32(60.0))


def predict(
    model: dict[str, np.ndarray],
    voltage,
    window_size: int = 100,
    hop_size: int = 1,
) -> tuple[np.ndarray, np.ndarray]:
    """Return held frequency and validity arrays matching the registered estimator cadence."""
    x = np.asarray(voltage, dtype=np.float64)
    if x.ndim != 1 or window_size != 100 or not 1 <= hop_size <= 10000:
        raise ValueError("Invalid PI-GRU input dimensions")
    if not np.isfinite(x).all():
        raise ValueError("PI-GRU input must be finite")
    hz = np.full(x.size, 60.0, dtype=np.float64)
    valid = np.zeros(x.size, dtype=bool)
    held, age = 60.0, 0
    for i in range(window_size - 1, x.size):
        if age:
            age -= 1
        else:
            held = _window(model, x[i - window_size + 1 : i + 1].astype(np.float32))
            age = hop_size - 1
        hz[i] = held
        valid[i] = True
    return hz, valid
