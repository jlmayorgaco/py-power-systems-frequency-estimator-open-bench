"""Checkpoint inspection rejects unverified and malformed inputs."""

import hashlib
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from openfreqbench.application import checkpoint_probe as probe


def test_missing_and_changed_never_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden_import(name: str) -> None:
        pytest.fail(f"Unexpected import {name}")

    monkeypatch.setattr(
        probe,
        "importlib",
        SimpleNamespace(import_module=forbidden_import),
    )
    assert probe.prepare_checkpoint(None)[1]["reason"] == "missing_checkpoint"
    assert probe.prepare_checkpoint(tmp_path / "missing")[1]["reason"] == (
        "missing_or_unreadable_checkpoint"
    )
    path = tmp_path / "changed.pt"
    path.write_bytes(b"not a checkpoint")
    estimator, info = probe.prepare_checkpoint(path)
    assert estimator is None
    assert info["status"] == "unavailable"
    assert info["reason"] == "checkpoint_hash_mismatch"
    assert info["weights_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert info["scoring_approved"] is False


def test_missing_torch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "pinned.pt"
    path.write_bytes(b"test")
    monkeypatch.setattr(probe, "PINNED_SHA256", hashlib.sha256(b"test").hexdigest())

    def missing(name: str) -> None:
        raise ImportError(name)

    monkeypatch.setattr(probe, "importlib", SimpleNamespace(import_module=missing))
    estimator, info = probe.prepare_checkpoint(path)
    assert estimator is None
    assert info["reason"] == "missing_torch"


def test_known_v2_rejected_before_loading(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = Path("legacy_sgsma/pi_gru_pmu_v2.pt")
    if not path.is_file():
        pytest.skip("Local checkpoint absent")

    def forbidden_import(name: str) -> None:
        pytest.fail(f"Unexpected import {name}")

    monkeypatch.setattr(
        probe,
        "importlib",
        SimpleNamespace(import_module=forbidden_import),
    )
    estimator, info = probe.prepare_checkpoint(path)
    assert estimator is None
    assert info["reason"] == "incompatible_v2_checkpoint"


def test_tensor_only_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "invalid.pt"
    path.write_bytes(b"test")
    monkeypatch.setattr(probe, "PINNED_SHA256", hashlib.sha256(b"test").hexdigest())

    def unsafe_load(stream: object, **kwargs: object) -> None:
        assert isinstance(stream, io.BytesIO)
        assert kwargs == {"map_location": "cpu", "weights_only": True}
        raise ValueError("unsafe")

    fake = SimpleNamespace(__version__="test", load=unsafe_load)
    monkeypatch.setattr(
        probe,
        "importlib",
        SimpleNamespace(import_module=lambda _: fake),
    )
    estimator, info = probe.prepare_checkpoint(path)
    assert estimator is None
    assert info["reason"] == "tensor_only_load_failed"


def test_wrong_shapes_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    torch = pytest.importorskip("torch")
    state = {k: torch.zeros(shape) for k, shape in probe.AMP_SHAPES.items()}
    state["conv.0.weight"] = torch.zeros(1)
    path = tmp_path / "wrong.pt"
    torch.save(state, path)
    monkeypatch.setattr(
        probe,
        "PINNED_SHA256",
        hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    estimator, info = probe.prepare_checkpoint(path)
    assert estimator is None
    assert info["reason"] == "strict_model_load_failed"


def test_pinned_checkpoint_reset_does_not_reopen(tmp_path: Path) -> None:
    pytest.importorskip("torch")
    path = Path("legacy_sgsma/pi_gru_pmu.pt")
    if not path.is_file():
        pytest.skip("Local checkpoint absent")
    local = tmp_path / "pinned.pt"
    local.write_bytes(path.read_bytes())
    estimator, info = probe.prepare_checkpoint(local)
    assert estimator is not None
    assert info["status"] == "available"
    assert info["scoring_approved"] is False
    local.unlink()
    with pytest.raises(ValueError, match="configuration is fixed"):
        estimator.reconfigure({"weights_path": "untrusted.pt"})
    estimator._config["weights_path"] = "untrusted.pt"
    estimator.reset()
    assert estimator.is_valid
    assert estimator._config["weights_path"] == ""
    assert not estimator.update(1.0).valid
