"""Regression checks on independent synthetic signals and frame controls."""

import csv
import json
import math

from scripts.profile_estimators import run


def test_bounded_frame_smoke_workload(tmp_path):
    def evaluate(directory):
        assert run(directory) < 5
        with (directory / "profile.csv").open(encoding="utf8", newline="") as stream:
            records = list(csv.DictReader(stream))
        assert len(records) == 12
        assert {r["scenario"] for r in records} == {"step", "ramp"}
        assert {r["snr_db"] for r in records} == {"10", "20", "30"}
        for record in records:
            for key in (
                "fe_abs_p95_hz",
                "interval_rfe_abs_p95_hz_s",
                "alg_latency_s",
                "avg_tte_ms",
                "avg_cpu_ms",
            ):
                assert math.isfinite(float(record[key])) and float(record[key]) >= 0
        return json.loads((directory / "summary.json").read_text(encoding="utf8"))

    first = evaluate(tmp_path / "first")
    second = evaluate(tmp_path / "second")
    assert first["results_sha256"] == second["results_sha256"]
    assert first["results"] == second["results"]


def test_cross_host_tolerance_diff(tmp_path):
    from pathlib import Path

    import pytest
    from scripts.repro_check import compare

    folder = tmp_path / "run"
    run(folder)
    reference = Path(__file__).resolve().parents[1] / "fixtures" / "frame-golden.json"
    actual = folder / "summary.json"
    passed, lines = compare(reference, actual)
    assert passed, [line for line in lines if "FAIL" in line]
    data = json.loads(actual.read_text(encoding="utf-8"))
    data["results"][0]["fe_abs_p95_hz"] *= 1.05
    actual.write_text(json.dumps(data), encoding="utf-8")
    ok, details = compare(reference, actual)
    assert not ok
    assert (
        len([row for row in details if "fe_abs_p95_hz" in row and "FAIL" in row]) == 1
    )
    data["results"].pop()
    actual.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="keys differ"):
        compare(reference, actual)
