"""Convert only the audited legacy PI-GRU checkpoint to a numeric local artifact.

The output is for local exploratory playback and is not a replacement for the
repository model audit. Pickle-capable loading is deliberately disallowed.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import zipfile

import numpy as np

CHECKPOINT_SHA256 = "6815926fc2f9e0aaec99ae7439cfb139022a478961224234bdd3d8dfc6fcc100"
SCHEMA = "ofb-pi-gru-numeric-v1"
EXPECTED = {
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
EXCLUDED = {
    "conv.2.num_batches_tracked",
    "fc_amp.0.weight",
    "fc_amp.0.bias",
    "fc_amp.2.weight",
    "fc_amp.2.bias",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _npy(array: np.ndarray) -> bytes:
    stream = io.BytesIO()
    np.lib.format.write_array(stream, np.ascontiguousarray(array), allow_pickle=False)
    return stream.getvalue()


def convert(checkpoint: Path, output: Path) -> dict:
    checkpoint = Path(checkpoint)
    output = Path(output)
    if output.resolve() == checkpoint.resolve() or output.exists():
        raise FileExistsError(
            "Choose a new output path; converter never overwrites files",
        )
    raw = checkpoint.read_bytes()
    source_digest = sha256(raw)
    if source_digest != CHECKPOINT_SHA256:
        raise ValueError("Checkpoint digest is not the pinned local PI-GRU file")
    import torch

    state = torch.load(io.BytesIO(raw), map_location="cpu", weights_only=True)
    if not isinstance(state, dict) or set(state) != set(EXPECTED) | EXCLUDED:
        raise ValueError("Unexpected PI-GRU checkpoint keys")
    arrays = {}
    tensor_digests = {}
    for key, shape in EXPECTED.items():
        tensor = state[key]
        if tuple(tensor.shape) != shape or tensor.dtype != torch.float32:
            raise ValueError(f"Unexpected tensor layout: {key}")
        array = np.asarray(tensor.detach().cpu().numpy(), dtype="<f4", order="C")
        if not np.isfinite(array).all() or array.nbytes > 1_000_000:
            raise ValueError(f"Invalid tensor values: {key}")
        arrays[key] = array
        tensor_digests[key] = sha256(array.tobytes(order="C"))
    meta = {
        "schema": SCHEMA,
        "checkpoint_sha256": source_digest,
        "architecture": {
            "window": 100,
            "channels": 1,
            "conv_channels": 32,
            "hidden": 128,
            "layers": 2,
            "directional": "forward",
            "frequency_head": True,
        },
        "tensors": {
            key: {
                "shape": list(EXPECTED[key]),
                "dtype": "<f4",
                "sha256": tensor_digests[key],
            }
            for key in sorted(EXPECTED)
        },
    }
    arrays["metadata"] = np.frombuffer(
        json.dumps(meta, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        dtype=np.uint8,
    ).copy()
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as archive:
        for key in sorted(arrays):
            info = zipfile.ZipInfo(f"{key}.npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 0
            info.external_attr = 0
            archive.writestr(info, _npy(arrays[key]))
    if output.stat().st_size > 1_000_000:
        output.unlink(missing_ok=True)
        raise ValueError("Converted artifact exceeds size limit")
    return {"artifact_sha256": sha256(output.read_bytes()), **meta}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(convert(args.input, args.output), sort_keys=True))
