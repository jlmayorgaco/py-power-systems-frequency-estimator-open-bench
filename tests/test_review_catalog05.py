"""Independent numerical and failure controls for catalog reviews 224, 229, 231."""

import csv
from pathlib import Path

import numpy as np
import pytest
from scipy import linalg
from scripts import esprit_recovery as esprit

from openfreqbench.application.checkpoint_probe import prepare_checkpoint
from openfreqbench.application.control_audit import (
    CANDIDATES,
    Trace,
    check_inventory,
    compare,
)
from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = Path(__file__).resolve().parents[1]


def test_crosswalk_counts_and_mask_negative_control():
    with (ROOT / "docs/next/evidencia/registro-224.csv").open(encoding="utf8") as f:
        names = [row["id"] for row in csv.DictReader(f)]
    with (ROOT / "docs/next/evidencia/controles-224.csv").open(encoding="utf8") as f:
        controls = list(csv.DictReader(f))
    assert len(names) == len(set(names)) == 40
    assert len(controls) == 16
    assert sum(bool(r["candidato_local"]) for r in controls) == 15
    assert {r["modulo"]: r["candidato_local"] or None for r in controls} == CANDIDATES
    check_inventory(names)
    with pytest.raises(ValueError):
        check_inventory([*names[:-1], names[0]])
    x = np.linspace(59, 61, 4001)
    mask = np.ones(4001, dtype=bool)
    same = compare(Trace(x), Trace(x.copy(), mask))
    shifted = compare(Trace(x), Trace(np.roll(x, 1), mask))
    assert same["numeric_differences"] == 0
    assert shifted["numeric_differences"] > 0


def test_both_svd_drivers_fail_then_next_window_recovers(monkeypatch):
    t = np.arange(200) / 10000
    v = np.cos(2 * np.pi * 59.3 * t + 0.37)
    calls = []

    def solver(h, driver):
        calls.append(driver)
        if len(calls) in (2, 3):
            raise np.linalg.LinAlgError("forced")
        return linalg.svd(h, full_matrices=False, lapack_driver="gesvd")

    monkeypatch.setattr(esprit, "decompose", solver)
    y, ledger = esprit.replay(v, retry=True)
    assert calls == ["gesdd", "gesdd", "gesvd", "gesdd", "gesdd"]
    assert [r["sample"] for r in ledger] == [169, 179, 189, 199]
    assert ledger[1]["status"] == "failed" and ledger[1]["primary_failed"]
    assert np.isnan(y[179:189]).all()
    np.testing.assert_allclose(y[189:], 59.3, atol=1e-8, rtol=0)


def test_mlp_first_frame_reconstructed_from_fitted_arrays():
    model = EstimatorRegistry.build("MLP_Window")
    fitted = model._model
    t = np.arange(512) / 10000
    raw = np.cos(2 * np.pi * 57.3 * t + 0.71)
    frame = raw / np.max(np.abs(raw))
    # Independent scalar dot products on the common central support.
    center = frame[128:384]
    energy = center @ center
    lags = np.array(
        [
            (
                center @ frame[128 + j * 8 : 384 + j * 8]
                + center @ frame[128 - j * 8 : 384 - j * 8]
            )
            / (2 * energy)
            for j in range(1, 17)
        ],
    )
    encoded = np.tanh(np.tanh(lags @ fitted.encoder[0]) @ fitted.encoder[1])
    expected = float(np.r_[lags[::4], encoded] @ fitted.readout + fitted.intercept)
    outputs = [model.update(float(v), float(s)) for v, s in zip(raw, t, strict=True)]
    assert not any(o.valid for o in outputs[:-1])
    assert outputs[-1].valid
    assert outputs[-1].frequency_hz == pytest.approx(expected, abs=1e-8)


def test_checkpoint_changed_bytes_rejected(tmp_path):
    path = tmp_path / "changed.pt"
    path.write_bytes(b"changed weights")
    model, info = prepare_checkpoint(path)
    assert model is None and info["reason"] == "checkpoint_hash_mismatch"
    assert info["scoring_approved"] is False
