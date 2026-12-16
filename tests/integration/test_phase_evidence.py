"""Replay a single archived case in each noise band and rescore the full panel."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest
from scripts import study_hybrid_phase as study

from openfreqbench.estimators.hybrid_adaptive import minimum_variance_weights, snr_band
from openfreqbench.estimators.hybrid_phase import PhaseBand, PhaseFusionEstimator

RECORDS = Path(__file__).resolve().parents[2] / "docs/next/validation/records"
PANEL = RECORDS / "hybrid-phase.csv"


def _bands() -> dict[int, PhaseBand]:
    raw = json.loads((RECORDS / "hybrid-phase-model.json").read_text(encoding="utf8"))
    assert sum(record["records"] for record in raw.values()) == 432
    return {
        int(key): PhaseBand(
            np.array(record["coefficients"]),
            np.array(record["moment"]),
        )
        for key, record in raw.items()
    }


def test_archived_panel_meets_the_registered_point_criterion():
    report = study.audit(PANEL)
    assert set(report) == {10, 20, 30}
    for group in report.values():
        assert group["failures"] == 0
        assert group["records"] == 576
        assert group["meets_target"] and group["gain_raw"] >= 0.05
    weights = {
        key: minimum_variance_weights(band.moment) for key, band in _bands().items()
    }
    assert not np.allclose(weights[10], weights[30])
    with PANEL.open(encoding="utf8", newline="") as source:
        for row in csv.DictReader(source):
            band = snr_band(float(row["observed_db"]))
            actual = [float(row[k]) for k in study.WEIGHTS]
            np.testing.assert_allclose(actual, weights[band], rtol=0, atol=1e-12)


@pytest.mark.parametrize("index", [0, 576 + 48, 1152 + 96])
def test_replay_archived_waveform_and_all_controls(index):
    with PANEL.open(encoding="utf8", newline="") as source:
        row = list(csv.DictReader(source))[index]
    sample = study.schedule(False)[index]
    measured, fft, failure = study._measure(sample)
    assert not failure and measured is not None
    result = PhaseFusionEstimator(_bands()).fuse(measured)
    actual = [
        fft,
        *measured.final_tracker_hz,
        *result.individual_hz,
        result.uniform_hz,
        result.frequency_hz,
    ]
    expected = [float(row[key]) for key in study.SCORES]
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-9)


@pytest.mark.parametrize(
    "column,corrupt,match",
    [
        ("seed", "99", "mismatch"),
        ("weight_SRF_PLL", "-0.3", "weights"),
        ("fusion", "nan", "frequency"),
    ],
)
def test_bad_evidence_rejected(tmp_path, column, corrupt, match):
    with PANEL.open(encoding="utf8", newline="") as source:
        row = next(csv.DictReader(source))
    row[column] = corrupt
    path = tmp_path / "bad.csv"
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match=match):
        study.audit(path)


def test_failures_disqualify_their_band(tmp_path):
    with PANEL.open(encoding="utf8", newline="") as source:
        rows = list(csv.DictReader(source))
    for index in (0, 576, 1152):
        rows[index]["failure"] = "invalid PLL"
    path = tmp_path / "failures.csv"
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for group in study.audit(path).values():
        assert group["failures"] == 1 and not group["meets_target"]
