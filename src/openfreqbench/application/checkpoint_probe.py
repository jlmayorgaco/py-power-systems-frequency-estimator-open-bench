"""Strict, local-only PI-GRU checkpoint inspection. Availability does not authorize scoring."""

from __future__ import annotations

import hashlib
import importlib
import io
from pathlib import Path
from typing import Any
import warnings

PINNED_SHA256 = "6815926fc2f9e0aaec99ae7439cfb139022a478961224234bdd3d8dfc6fcc100"
INCOMPATIBLE_SHA256 = "0e8b2d9e75fc18da94f9d31e9e277c106361ae5a02e6e016deed883f077b1d6f"
MAX_BYTES = 64 * 1024 * 1024
AMP_SHAPES = {
    "fc_amp.0.weight": (32, 128),
    "fc_amp.0.bias": (32,),
    "fc_amp.2.weight": (1, 32),
    "fc_amp.2.bias": (1,),
}


def prepare_checkpoint(path: Path | None) -> tuple[Any | None, dict[str, Any]]:
    """Inspect only the pinned checkpoint and return a reset-safe CPU estimator.

    The verified bytes are loaded with weights_only=True. Reset uses the verified
    in-memory tensors and never reopens the caller's path. No scoring approval is
    implied by successful structural preparation.
    """
    info: dict[str, Any] = {
        "status": "unavailable",
        "reason": None,
        "weights_sha256": None,
        "torch_version": None,
        "method": "PI_GRU",
        "model_family": "Conv1d-GRU-attention frequency regressor",
        "inference": "CPU eval, sliding scalar voltage window",
        "training_procedure": "unverified",
        "device": "cpu",
        "window_samples": 100,
        "input_shape": [1, 100, 1],
        "hidden_dim": 128,
        "num_layers": 2,
        "hop_samples": 1,
        "future_samples": 0,
        "training_recipe": "unverified",
        "training_seed": "unverified",
        "training_license": "unknown",
        "independent_split": "unknown",
        "input_scaling": "unverified",
        "scoring_approved": False,
    }

    def fail(reason: str) -> tuple[None, dict[str, Any]]:
        info["reason"] = reason
        return None, info

    if path is None:
        return fail("missing_checkpoint")
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except OSError:
        return fail("missing_or_unreadable_checkpoint")
    if len(data) > MAX_BYTES:
        return fail("checkpoint_too_large")
    digest = hashlib.sha256(data).hexdigest()
    info["weights_sha256"] = digest
    if digest == INCOMPATIBLE_SHA256:
        return fail("incompatible_v2_checkpoint")
    if digest != PINNED_SHA256:
        return fail("checkpoint_hash_mismatch")

    try:
        torch = importlib.import_module("torch")
    except ImportError:
        return fail("missing_torch")
    except Exception:
        return fail("torch_import_failed")
    info["torch_version"] = str(torch.__version__)
    try:
        state = torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)
    except Exception:
        return fail("tensor_only_load_failed")
    if not isinstance(state, dict) or not state:
        return fail("invalid_state")
    if not all(
        isinstance(k, str)
        and type(v) is torch.Tensor
        and v.device.type == "cpu"
        and bool(torch.isfinite(v).all())
        for k, v in state.items()
    ):
        return fail("invalid_state")
    for key, shape in AMP_SHAPES.items():
        if (
            key not in state
            or tuple(state[key].shape) != shape
            or state[key].dtype != torch.float32
        ):
            return fail("invalid_amplitude_head")
    frequency_state = {k: v for k, v in state.items() if k not in AMP_SHAPES}

    from openfreqbench.estimators.monophasic.f4_data_driven.pi_gru import PIGRUEstimator

    class VerifiedPIGRU(PIGRUEstimator):
        def reconfigure(self, config: dict[str, Any]) -> None:
            if any(
                key not in self._config or self._config[key] != value
                for key, value in config.items()
            ):
                raise ValueError("Verified PI-GRU configuration is fixed")
            self.reset()

        def reset(self) -> None:
            # The registered implementation constructs the architecture here.
            # An empty path prevents its loader from accessing any file.
            self._config["weights_path"] = ""
            with torch.random.fork_rng(devices=[]), warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="PI-GRU weights not found.*")
                super().reset()
            expected = self.model.state_dict()
            if set(expected) != set(frequency_state):
                raise ValueError("checkpoint keys differ from registered model")
            if any(
                expected[k].shape != v.shape or expected[k].dtype != v.dtype
                for k, v in frequency_state.items()
            ):
                raise ValueError(
                    "checkpoint dimensions or dtypes differ from registered model",
                )
            self.model.load_state_dict(frequency_state, strict=True)
            self.model.eval()
            self.is_valid = True

    try:
        estimator = VerifiedPIGRU(config={"weights_path": ""})
        if not estimator.is_valid:
            return fail("invalid_state")
    except Exception:
        return fail("strict_model_load_failed")
    info.update(
        status="available",
        reason=None,
        state_shapes={k: list(v.shape) for k, v in sorted(state.items())},
    )
    return estimator, info
