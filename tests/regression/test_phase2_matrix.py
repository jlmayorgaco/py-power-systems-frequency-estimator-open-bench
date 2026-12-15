"""Synthetic acceptance checks for the P03 Phase 2 matrix audit."""

from copy import deepcopy
import json
from pathlib import Path

import pytest
from scripts.check_phase2 import audit_records, expected_keys, load_profile

ROOT = Path(__file__).parents[2]
PROFILE_PATH = ROOT / "docs" / "next" / "profiles" / "phase2.yaml"


def _small_profile():
    profile = deepcopy(load_profile(PROFILE_PATH))
    profile["scenarios"] = ["A", "IBR_Multi_Event"]
    profile["methods"] = ["M1", "M2"]
    profile["seeds"] = {"start": 7, "count": 2, "step": 1}
    profile["expected_positions"] = 8
    profile["ibr_case"]["expected_positions"] = 4
    return profile


def _record(scenario="A", method="M1", seed=7, **kwargs):
    return {"scenario": scenario, "method": method, "seed": seed, **kwargs}


def test_profile_generates_positions_without_claiming_trace_availability():
    profile = load_profile(PROFILE_PATH)
    keys = expected_keys(profile)
    assert len(keys) == 7_140
    assert sum(key[0] == "IBR_Multi_Event" for key in keys) == 510
    assert {key[2] for key in keys} == set(range(20260609, 20260639))
    assert profile["provenance"]["capture_signals"] is False
    assert profile["ibr_case"]["corrected_status"] == "requires_resimulation"
    assert profile["no_values_included"] is True


def test_row_hash_index_has_510_identity_keys_without_raw_metric_values():
    manifest_path = (
        ROOT / "tests" / "fixtures" / "ibr_reference" / "historical_rows_manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["entries"]
    assert (
        len(entries)
        == len({(entry["method"], entry["seed"]) for entry in entries})
        == 510
    )
    assert all(len(entry["source_row_sha256"]) == 64 for entry in entries)
    assert all(not ("metrics" in entry or "m1_rmse_hz" in entry) for entry in entries)


def test_duplicate_row_is_detected():
    profile = _small_profile()
    row = _record()
    report = audit_records(profile, [row, dict(row)])
    assert report["duplicate_positions"] == [("A", "M1", 7)]


def test_missing_seed_is_detected_separately_from_duplicates():
    profile = _small_profile()
    records = [
        _record(scenario=s, method=m, seed=seed)
        for s, m, seed in expected_keys(profile)
        if seed != 8
    ]
    report = audit_records(profile, records)
    assert report["duplicate_positions"] == []
    assert report["missing_position_count"] == 4
    assert all(key[2] == 8 for key in report["missing_positions_sample"])


def test_different_voltage_pair_is_reported():
    profile = _small_profile()
    report = audit_records(
        profile,
        [
            _record(method="M1", voltage_sha256="a" * 64),
            _record(method="M2", voltage_sha256="b" * 64),
        ],
    )
    assert report["voltage_mismatches"] == [("A", 7)]


def test_reference_delta_requires_matching_voltage_identity():
    profile = _small_profile()
    pair = _record(
        scenario="IBR_Multi_Event",
        historical_voltage_sha256="c" * 64,
        phase_derived_voltage_sha256="c" * 64,
        historical_metrics={"m1_rmse_hz": 0.7},
        phase_derived_metrics={"m1_rmse_hz": 0.2},
    )
    report = audit_records(profile, [pair])
    comparison = next(
        item
        for item in report["ibr_comparisons"]
        if item["key"] == ("IBR_Multi_Event", "M1", 7)
    )
    assert comparison["status"] == "delta_computed_same_voltage"
    assert comparison["original_minus_corrected"]["m1_rmse_hz"] == pytest.approx(0.5)

    pair["phase_derived_voltage_sha256"] = "d" * 64
    comparison = next(
        item
        for item in audit_records(profile, [pair])["ibr_comparisons"]
        if item["key"] == ("IBR_Multi_Event", "M1", 7)
    )
    assert comparison["status"] == "different_voltage_requires_new_simulation"
    assert comparison["original_minus_corrected"] == {}
