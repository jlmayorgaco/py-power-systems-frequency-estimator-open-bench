"""Integrate the selectable registry paths with the fixed 230-v1 replay."""

import csv

import numpy as np
import pytest
from scripts.outlier_audit import RECORDS
from scripts.rls_policies import campaign, first_interval

from openfreqbench.application.control_audit import COUNT, EVENT, Trace


def test_interval_counts_start_and_censors_short_or_interrupted_support():
    valid = np.zeros(COUNT, dtype=bool)
    hz = np.full(COUNT, 60.0)
    valid[EVENT : EVENT + 200] = True
    assert first_interval(Trace(hz, valid), hz) is None
    valid[EVENT + 200] = True
    assert first_interval(Trace(hz, valid), hz) == 0.1
    valid[EVENT + 83] = False
    assert first_interval(Trace(hz, valid), hz) is None
    valid[-200:] = True
    assert first_interval(Trace(hz, valid), hz) == 180.1


def test_actual_registry_matches_replay_and_keeps_negative_controls(tmp_path):
    output = tmp_path / "study"
    campaign(output)
    with (output / "policies.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(RECORDS) * 4
    assert len(list(output.glob("*.npz"))) == len(rows)
    for row in rows:
        assert float(row["missing_ms"]) == 0
        assert row["first_valid_index"] == (
            "999" if row["startup"] == "padded-v1" else "1099"
        )
    with np.load(output / "nominal-padded-v1-legacy-v1.npz") as data:
        assert data["limit_active"].sum() == 32
        assert data["output_hz"][2106] == pytest.approx(40.250766, abs=1e-6)
    with np.load(output / "nominal-measured-v1-joseph-v1.npz") as data:
        assert not data["limit_active"].any()
        np.testing.assert_allclose(
            data["output_hz"][data["valid"]],
            60.0,
            rtol=0,
            atol=1e-9,
        )
    measured = {
        (r["case"], r["covariance"]): r for r in rows if r["startup"] == "measured-v1"
    }
    assert float(measured["step", "joseph-v1"]["over_ms"]) > 190
    assert measured["step", "joseph-v1"]["first_20ms_in_band_ms"] == ""
    assert float(measured["phase_step", "joseph-v1"]["peak_hz"]) > 0.5
    assert float(measured["phase_step", "legacy-v1"]["peak_hz"]) < 0.1
    with pytest.raises(FileExistsError):
        campaign(output)
