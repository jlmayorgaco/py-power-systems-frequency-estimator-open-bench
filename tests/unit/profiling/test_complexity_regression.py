"""Regression comparison requires measured run summaries and clear method matches."""

import json

import pytest
from scripts.calibrate_complexity import main

from openfreqbench.profiling.complexity_regression import compare_tte_summaries


def _summary(values: dict[str, float]) -> dict[str, object]:
    return {
        "schema": "ofb-tte-v1",
        "unit": "one method on one full realization",
        "methods": {
            name: {"wall_ms": {"status": "measured", "mean": value}}
            for name, value in values.items()
        },
    }


def test_reference_comparison_reports_per_method_threshold() -> None:
    report = compare_tte_summaries(
        _summary({"a": 10, "b": 20}),
        _summary({"a": 11, "b": 25}),
    )
    assert not report["passed"]
    assert report["failed_methods"] == ["b"]
    assert report["methods"]["a"]["regression_percent"] == pytest.approx(10)
    assert not report["methods"]["a"]["exceeds_threshold"]


def test_missing_measurements_and_method_mismatch_fail_closed() -> None:
    missing = _summary({"a": 10})
    missing["methods"]["a"]["wall_ms"] = {
        "status": "below_clock_resolution",
        "mean": None,
    }
    with pytest.raises(ValueError, match="no measured"):
        compare_tte_summaries(_summary({"a": 10}), missing)
    with pytest.raises(ValueError, match="method sets differ"):
        compare_tte_summaries(_summary({"a": 10}), _summary({"b": 10}))


def test_cli_reads_supplied_reference_and_exits_on_regression(tmp_path, capsys) -> None:
    baseline = tmp_path / "baseline.json"
    current = tmp_path / "current.json"
    baseline.write_text(json.dumps(_summary({"a": 10})), encoding="utf8")
    current.write_text(json.dumps(_summary({"a": 12})), encoding="utf8")
    code = main(["compare", "--baseline", str(baseline), "--current", str(current)])
    assert code == 1
    assert json.loads(capsys.readouterr().out)["failed_methods"] == ["a"]
