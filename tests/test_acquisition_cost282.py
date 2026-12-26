"""Checks for the post-hoc acquisition repair cost supplement."""

from __future__ import annotations

import json

import numpy as np
from scripts import acquisition282 as acq, acquisition282_cost as cost


def test_measurement_is_paired_balanced_and_contains_per_sample_costs():
    result = cost.measure(repeats=4, warmups=1, batch=3)

    assert result["schema"] == "acquisition-282-repair-cost-v1"
    assert result["method"]["nominal_hz"] == [50, 60]
    assert len(result["raw_paired_measurements"]) == 8
    for frequency in (50, 60):
        pairs = [
            row
            for row in result["raw_paired_measurements"]
            if row["nominal_hz"] == frequency
        ]
        assert [row["order"] for row in pairs] == [
            ["hold", "linear"],
            ["linear", "hold"],
            ["hold", "linear"],
            ["linear", "hold"],
        ]
        assert len({row["input_sha256"] for row in pairs}) == 1
        for row in pairs:
            assert set(row["measurements"]) == {"hold", "linear"}
            for sample in row["measurements"].values():
                assert sample["elapsed_ns"] >= 0
                assert sample["process_cpu_ns"] >= 0
                assert sample["elapsed_ns_per_sample"] == (
                    sample["elapsed_ns"] / (3 * acq.N)
                )
                assert sample["process_cpu_ns_per_sample"] == (
                    sample["process_cpu_ns"] / (3 * acq.N)
                )
    assert "no threshold" in result["claim_limit"]


def test_input_cases_use_identical_deterministic_loss_pattern():
    for frequency in (50, 60):
        values = cost._input(frequency)
        index = np.arange(acq.N)
        missing = (index * 17 + 3) % 101 == 0
        missing[slice(*cost.GAP)] = True
        np.testing.assert_array_equal(np.isnan(values), missing)
        assert np.isfinite(values[~missing]).all()


def test_cli_writes_json_evidence(tmp_path):
    output = tmp_path / "nested" / "cost.json"
    assert (
        cost.main(
            [
                "--output",
                str(output),
                "--repeats",
                "1",
                "--warmups",
                "0",
                "--batch",
                "2",
            ],
        )
        == 0
    )
    parsed = json.loads(output.read_text(encoding="utf-8"))
    assert parsed["schema"] == "acquisition-282-repair-cost-v1"
    assert parsed["environment"]["python"]
    assert parsed["environment"]["numpy"]
    assert len(parsed["raw_paired_measurements"]) == 2


def test_stored_cost_evidence_denominators():
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[1]
        / "docs/next/evidencia/acquisition282-suplemento/repair-cost.json"
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    method = data["method"]
    denominator = method["samples_per_input"] * method["batch"]
    assert denominator == 8001 * 2048
    rows = data["raw_paired_measurements"]
    assert len(rows) == 60
    assert {(row["nominal_hz"], row["repeat"]) for row in rows} == {
        (f, i) for f in (50, 60) for i in range(30)
    }
    for row in rows:
        assert row["input_sha256"] == method["input_sha256"][str(row["nominal_hz"])]
        assert set(row["measurements"]) == {"hold", "linear"}
        for m in row["measurements"].values():
            for key in ("elapsed_ns", "process_cpu_ns"):
                assert m[key + "_per_sample"] == m[key] / denominator
