from pathlib import Path

import numpy as np
import pytest
from scripts.convert_gru_web import CHECKPOINT_SHA256, convert
from web.panel.gru_web import ARTIFACT_SHA256, load_model, predict

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT = ROOT / "legacy_sgsma/pi_gru_pmu.pt"


def test_converter_is_exact_pinned_deterministic_and_never_overwrites(tmp_path):
    if not CHECKPOINT.is_file():
        pytest.skip("private/local PI-GRU checkpoint is absent")
    pytest.importorskip("torch")
    a, b = tmp_path / "first.npz", tmp_path / "second.npz"
    first = convert(CHECKPOINT, a)
    assert convert(CHECKPOINT, b) == first
    assert first["checkpoint_sha256"] == CHECKPOINT_SHA256
    assert first["artifact_sha256"] == ARTIFACT_SHA256
    assert a.read_bytes() == b.read_bytes()
    with pytest.raises(FileExistsError):
        convert(CHECKPOINT, a)
    wrong = tmp_path / "wrong.pt"
    wrong.write_bytes(b"not the pinned checkpoint")
    with pytest.raises(ValueError, match="digest"):
        convert(wrong, tmp_path / "rejected.npz")


def test_numpy_inference_matches_pinned_torch_estimator_windows(tmp_path):
    if not CHECKPOINT.is_file():
        pytest.skip("private/local PI-GRU checkpoint is absent")
    pytest.importorskip("torch")
    converted = tmp_path / "local.npz"
    convert(CHECKPOINT, converted)
    params = load_model(converted)
    from openfreqbench.estimators.monophasic.f4_data_driven.pi_gru import PIGRUEstimator

    config = {"window_size": 100, "hop_size": 25, "weights_path": str(CHECKPOINT)}
    original = PIGRUEstimator(config=config)
    rng = np.random.default_rng(238)
    voltage = (
        0.8 * np.cos(2 * np.pi * 60 * np.arange(400) / 10000 + 0.31)
        + 0.02 * rng.standard_normal(400)
    ).astype(np.float64)
    expected = np.asarray(
        [
            original.update(float(v), i / 10000).frequency_hz
            for i, v in enumerate(voltage)
        ],
    )
    actual, valid = predict(params, voltage, window_size=100, hop_size=25)
    expected_valid = np.zeros(len(voltage), dtype=bool)
    expected_valid[99:] = True
    np.testing.assert_array_equal(valid, expected_valid)
    np.testing.assert_allclose(actual[valid], expected[valid], rtol=0, atol=2e-4)
    np.testing.assert_array_equal(actual[~valid], np.full(99, 60.0))


def test_loader_rejects_artifact_digest_change(tmp_path):
    if not CHECKPOINT.is_file():
        pytest.skip("private/local PI-GRU checkpoint is absent")
    pytest.importorskip("torch")
    artifact = tmp_path / "local.npz"
    convert(CHECKPOINT, artifact)
    damaged = bytearray(artifact.read_bytes())
    damaged[-1] ^= 1
    artifact.write_bytes(damaged)
    with pytest.raises(ValueError, match="digest"):
        load_model(artifact)
