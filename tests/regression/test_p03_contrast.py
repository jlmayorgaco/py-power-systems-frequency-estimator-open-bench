"""Portable synthetic controls for P03/Q1 contrast metadata and diagnostics."""

import csv
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))
from scripts.import_p03_cases import compare_objects, validate_extract  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "p03"


def _result(
    *,
    method="ZeroCrossing",
    implementation="q1-core",
    nominal=60.0,
    offset=0.2,
    mask=None,
):
    fs_hz = 1000.0
    times = np.arange(10, dtype=float) / fs_hz
    truth = np.full(10, 60.0)
    valid = [True] * 10 if mask is None else list(mask)
    return {
        "case_id": "synthetic-sine",
        "method_id": method,
        "implementation_id": implementation,
        "nominal_hz": nominal,
        "fs_hz": fs_hz,
        "parameters": {"signal": "synthetic constant frequency"},
        "units": {"time": "s", "voltage": "p.u.", "frequency": "Hz"},
        "provenance": {
            "repository": "synthetic-test",
            "revision": "fixture-v1",
            "path": "synthetic",
        },
        "code_sha256": "a" * 64,
        "mask_available": True,
        "time_s": times.tolist(),
        "voltage_pu": np.sin(2 * np.pi * 60 * times).tolist(),
        "reference_hz": truth.tolist(),
        "estimate_hz": (truth + offset).tolist(),
        "valid": valid,
    }


def test_synthetic_control_traces_have_portable_units_parameters_and_hashes():
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["external_method_results_included"] is False
    assert {case["case_id"] for case in manifest["cases"]} == {
        "sine",
        "ramp",
        "phase_jump",
    }
    for case in manifest["cases"]:
        trace = FIXTURES / case["trace_file"]
        assert hashlib.sha256(trace.read_bytes()).hexdigest() == case["trace_sha256"]
        assert case["nominal_hz"] == 60.0 and case["fs_hz"] == 1000.0
        assert case["mask_available"] is False and case["code_sha256"] is None
        with trace.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 300
        assert set(rows[0]) == {"time_s", "voltage_pu", "reference_hz"}


@pytest.mark.parametrize("case_id", ["sine", "ramp", "phase_jump"])
def test_synthetic_control_error_is_measured_by_region(case_id):
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    case = next(item for item in manifest["cases"] if item["case_id"] == case_id)
    with (FIXTURES / case["trace_file"]).open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    times = np.array([float(row["time_s"]) for row in rows])
    voltage = np.array([float(row["voltage_pu"]) for row in rows])
    truth = np.array([float(row["reference_hz"]) for row in rows])

    def output(label, bias):
        result = _result(method="ZeroCrossing", implementation=label, offset=0.0)
        result.update(
            {
                "case_id": case_id,
                "nominal_hz": case["nominal_hz"],
                "fs_hz": case["fs_hz"],
                "parameters": case["parameters"],
                "time_s": times.tolist(),
                "voltage_pu": voltage.tolist(),
                "reference_hz": truth.tolist(),
                "estimate_hz": (truth + bias).tolist(),
                "valid": [True] * len(times),
            },
        )
        return result

    cut = int(case.get("parameters", {}).get("event_s", 0.1) * case["fs_hz"])
    regions = {"pre_event": (0, cut), "post_event": (cut, len(times))}
    report = compare_objects(
        output("q1-adapter", 0.01),
        output("q1-core", 0.03),
        regions=regions,
    )
    assert report["status"] == "comparable"
    assert report["comparison_kind"] == "engine_parity"
    assert report["left_error_by_region"]["pre_event"]["mae_hz"] == pytest.approx(0.01)
    assert report["right_error_by_region"]["post_event"]["mae_hz"] == pytest.approx(
        0.03,
    )


def test_extract_requires_units_mask_fingerprint_and_source_provenance():
    result = _result()
    assert validate_extract(result) == []
    incomplete = dict(result, code_sha256=None, mask_available=False)
    issues = validate_extract(incomplete)
    assert "missing:validity_mask" in issues
    assert "missing_or_invalid:code_sha256" in issues


def test_nominal_mismatch_is_reported_as_incompatible():
    report = compare_objects(_result(), _result(nominal=50.0), regions={"all": (0, 10)})
    assert report["status"] == "incompatible_nominal"


def test_first_mask_divergence_keeps_index_and_both_values():
    left = _result(
        method="ZCD",
        implementation="p03",
        mask=[True, True, False, *([True] * 7)],
    )
    right = _result(method="ZeroCrossing", implementation="q1-core")
    report = compare_objects(left, right, regions={"all": (0, 10)})
    assert report["status"] == "comparable"
    assert report["comparison_kind"] == "definition_divergence"
    assert report["mask_first_disagreement"] == {
        "index": 2,
        "left": False,
        "right": True,
    }


def test_truth_error_is_reported_separately_from_engine_parity():
    left = _result(method="ZeroCrossing", implementation="q1-adapter", offset=0.2)
    right = _result(method="ZeroCrossing", implementation="q1-core", offset=0.2)
    report = compare_objects(
        left,
        right,
        regions={"prefault": (0, 5), "postfault": (5, 10)},
    )
    assert report["comparison_kind"] == "engine_parity"
    assert report["frequency_first_disagreement"] is None
    assert report["left_error_by_region"]["prefault"]["mae_hz"] == pytest.approx(0.2)
    assert report["left_error_by_region"]["postfault"]["mae_hz"] == pytest.approx(0.2)
    assert report["truth_error_and_parity_are_distinct"] is True
