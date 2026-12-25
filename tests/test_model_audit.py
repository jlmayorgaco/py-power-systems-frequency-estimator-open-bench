"""CLI and independent recovery checks for the streaming-only diagnostics."""

from hashlib import sha256
import json
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from openfreqbench.application import model_audit as audit
from openfreqbench.cli.app import app

runner = CliRunner()


def test_cli_model_report_recovery_and_tampering(tmp_path):
    destination = tmp_path / "catalog"
    result = runner.invoke(app, ["models", "-o", str(destination)])
    assert result.exit_code == 0, result.output
    assert "PI_GRU unavailable" in result.output
    assert "missing_checkpoint" in result.output
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf8"))
    assert not manifest["accuracy_evidence"]
    assert manifest["track"] == "streaming"
    assert len(manifest["models"]) == 10
    assert len(list(destination.glob("*.npz"))) == 8
    for line in (destination / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split("  ")
        assert sha256((destination / filename).read_bytes()).hexdigest() == digest
    for row in manifest["models"]:
        assert not row["accuracy_evidence"]
        assert row["preparation_ms"] >= 0
        if row["name"] == "PI_GRU":
            assert row["inference_us_per_sample"] is None
            assert row["checkpoint"]["scoring_approved"] is False
            continue
        assert row["status"] == "available", row
        assert row["inference_us_per_sample"] > 0
        assert [r["tone_hz"] for r in row["probes"]] == list(audit.TONES)
        assert all(r["first_valid"] == row["window_samples"] - 1 for r in row["probes"])
        if row["kind"] == "random_features":
            recovered = audit.read_fitted_arrays(destination, row)
            assert {"encoder.0", "intercept", "readout"} <= recovered.keys()
        # No confirmation split is registered, so nothing is accuracy-qualified.
        learned = row["provenance"]["learned"]
        expected = "diagnostic_only" if learned else "not_applicable"
        assert row["qualification"]["status"] == expected
        assert row["qualification"]["reasons"]
        assert row["memory"]["stream_peak_bytes"] > 0
        assert set(row["heldout"]) == {"clean", "30dB"}
    page = (destination / "index.html").read_text(encoding="utf8")
    for title in ("Accuracy eligibility", "Memory", "Held-out tones"):
        assert f"<h2>{title}</h2>" in page
    assert "weights_unavailable: missing_checkpoint" in page
    assert "confirmation_unregistered" in result.output
    row = next(item for item in manifest["models"] if item["name"] == "MLP_Window")
    row["weight_identity"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="identity"):
        audit.read_fitted_arrays(destination, row)
    (destination / row["archive"]["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        audit.read_fitted_arrays(destination, row)
    assert runner.invoke(app, ["models", "-o", str(destination)]).exit_code == 1


def test_static_catalog_does_not_construct_models(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected model construction")

    monkeypatch.setattr(audit.EstimatorRegistry, "build", forbidden)
    result = runner.invoke(app, ["list", "models"])
    assert result.exit_code == 0
    assert "PI_GRU" in result.output
    assert "Koopman" in result.output


def test_offline_and_scaffolds_excluded_before_construction(tmp_path, monkeypatch):
    card = next(c for c in audit.inventory() if c["kind"] == "numerical")
    for future, stub in [(1, False), (0, True)]:
        monkeypatch.setattr(
            audit.EstimatorRegistry,
            "is_scaffold",
            lambda _, flag=stub: flag,
        )
        result = audit._inspect(dict(card, future_samples=future), None, 7, tmp_path)
        assert result["status"] == "unavailable"
        assert result["preparation_ms"] is None
        assert "probes" not in result


def test_constant_passthrough_rejected():
    model = SimpleNamespace(
        update=lambda *_: SimpleNamespace(frequency_hz=60.0, valid=True),
        reset=lambda: None,
    )
    card = {"kind": "numerical", "window_samples": 1, "hop_samples": 1}
    with pytest.raises(ValueError, match="Constant"):
        audit._probe(model, card, seed=7)


@pytest.mark.parametrize("seed", [-1, 197040, 197041])
def test_reused_seeds_refused_before_writing(tmp_path, seed):
    with pytest.raises(ValueError):
        audit.inspect_models(tmp_path / "unwritten", seed=seed)
    assert not (tmp_path / "unwritten").exists()


def test_registry_offline_declaration_is_respected(monkeypatch, tmp_path):
    from dataclasses import replace

    cls = audit.EstimatorRegistry.get("MLP_Window")
    monkeypatch.setattr(cls, "SPEC", replace(cls.SPEC, latency_type="offline"))
    card = next(item for item in audit.inventory() if item["name"] == "MLP_Window")
    assert card["future_samples"] is None
    assert "monophasic/f4_data_driven/temporal_cnn.py" in card["source_sha256"]
    row = audit._inspect(card, None, 7, tmp_path)
    assert row["track"] == "offline_or_unknown"
    assert row["status"] == "unavailable"
    assert row["preparation_ms"] is None
