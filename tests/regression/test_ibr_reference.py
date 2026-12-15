"""Regression checks for the historical IBR reference discrepancy."""

import hashlib
import json
from pathlib import Path

import numpy as np

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "ibr_reference"
FIXTURE = FIXTURE_DIR / "seed_20260612.json"


def _phase_and_voltage(t: np.ndarray, p: dict) -> tuple[np.ndarray, np.ndarray]:
    elapsed = np.maximum(t - p["event_s"], 0.0)
    phase = 2 * np.pi * (
        p["carrier_hz"] * t + 0.5 * p["ramp_slope_hz_s"] * elapsed**2
    ) + p["phase_modulation_rad"] * np.cos(2 * np.pi * p["phase_modulation_hz"] * t)
    active = t >= p["event_s"]
    voltage = np.where(active, p["voltage_amplitude_pu"], 1.0) * np.sin(phase)
    return phase, voltage


def test_synthetic_fixture_reconstructs_both_reference_values_and_same_voltage():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    p = data["parameters"]
    tol = data["expected"]["tolerance_hz"]
    t0 = p["sample_time_s"]
    _, voltage = _phase_and_voltage(np.array([t0]), p)
    # The analytic derivative of the declared phase model.
    derived = (
        p["carrier_hz"]
        + p["ramp_slope_hz_s"] * (t0 - p["event_s"])
        - p["phase_modulation_rad"]
        * p["phase_modulation_hz"]
        * np.sin(2 * np.pi * p["phase_modulation_hz"] * t0)
    )
    modulation_derivative = (
        -p["phase_modulation_rad"]
        * p["phase_modulation_hz"]
        * np.sin(2 * np.pi * p["phase_modulation_hz"] * t0)
    )
    historical = p["imposed_historical_frequency_hz"] + modulation_derivative
    assert abs(derived - data["expected"]["phase_derived_reference_hz"]) < tol
    assert abs(historical - data["expected"]["historical_reference_hz"]) < tol
    assert abs(p["imposed_historical_frequency_hz"] - 56.80127903921245) < 1e-12
    alternate = {**p, "imposed_historical_frequency_hz": float(derived)}
    interior = t0 + np.array([-1e-6, 0.0, 1e-6])
    phase, original_voltage = _phase_and_voltage(interior, p)
    _, corrected_voltage = _phase_and_voltage(interior, alternate)
    np.testing.assert_array_equal(original_voltage, corrected_voltage)
    np.testing.assert_array_equal(voltage, corrected_voltage[1:2])
    assert abs((phase[2] - phase[0]) / (4e-6 * np.pi) - derived) < tol


def test_incompatible_historical_reference_is_detected():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    p, expected = data["parameters"], data["expected"]
    t0 = p["sample_time_s"]
    phase_derived = (
        p["carrier_hz"]
        + p["ramp_slope_hz_s"] * (t0 - p["event_s"])
        - p["phase_modulation_rad"]
        * p["phase_modulation_hz"]
        * np.sin(2 * np.pi * p["phase_modulation_hz"] * t0)
    )
    assert (
        abs(phase_derived - p["imposed_historical_frequency_hz"])
        > expected["tolerance_hz"]
    )


def test_historical_row_and_seed_counts_are_reported_but_not_fabricated():
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))["expected"]
    manifest = json.loads(
        (FIXTURE_DIR / "historical_rows_manifest.json").read_text(encoding="utf-8"),
    )
    entries = manifest["entries"]
    seeds = {entry["seed"] for entry in entries}
    keys = {(entry["method"], entry["seed"]) for entry in entries}
    assert len(entries) == expected["reported_historical_rows"] == 510
    assert len(seeds) == expected["reported_seed_count"] == 30
    assert len(keys) == 510
    assert all(sum(entry["seed"] == seed for entry in entries) == 17 for seed in seeds)
    assert expected["row_level_historical_data_available"] is False
    assert expected["summary_row_index_available"] is True
    for entry in entries:
        assert len(entry["source_row_sha256"]) == 64
        assert len(entry["index_entry_sha256"]) == 64
        payload = {
            key: entry[key] for key in ("method", "seed", "source", "source_row_sha256")
        }
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
        assert hashlib.sha256(canonical).hexdigest() == entry["index_entry_sha256"]
    assert all(
        not Path(source["source"]).is_absolute() for source in manifest["source_files"]
    )
    assert manifest["synthetic_case_parameters"]["seed"] == 20260612
    assert "not recalculated" in expected["aggregate_recalculation_status"]
