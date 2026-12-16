"""Machine trial comparison handles agreement and absent clock data."""

import json

import pytest
from scripts import machine_trial


def _record(clock: float | None, values: list[int]) -> dict[str, object]:
    return {
        "schema": "ofb-machine-trial-v1",
        "suite_sha256": "a" * 64,
        "suite": "examples/paired_ibr.yaml",
        "workers": 1,
        "realizations": 2,
        "seeds": [42, 43],
        "methods": ["ZeroCrossing"],
        "machine": {"cpu_clock_mhz": clock},
        "tte_ns": {"ZeroCrossing": values},
    }


def test_compare_normalizes_and_passes_within_ten_percent(tmp_path) -> None:
    source, reference, report = (
        tmp_path / name for name in ("s.json", "r.json", "o.json")
    )
    source.write_text(json.dumps(_record(2000, [100, 100])))
    reference.write_text(json.dumps(_record(1000, [200, 200])))
    machine_trial.compare(source, reference, report)
    result = json.loads(report.read_text())
    assert result["methods"]["ZeroCrossing"]["status"] == "pass"
    assert (
        result["methods"]["ZeroCrossing"]["normalized_source"]["normalized_tte_ns"]
        == 200
    )


def test_compare_reports_missing_clock_as_inconclusive(tmp_path) -> None:
    source, reference, report = (
        tmp_path / name for name in ("s.json", "r.json", "o.json")
    )
    source.write_text(json.dumps(_record(None, [100, 100])))
    reference.write_text(json.dumps(_record(1000, [100, 100])))
    machine_trial.compare(source, reference, report)
    assert (
        json.loads(report.read_text())["methods"]["ZeroCrossing"]["status"]
        == "inconclusive"
    )


def test_compare_rejects_incompatible_suites_and_bad_counts(tmp_path) -> None:
    source, reference, report = (
        tmp_path / name for name in ("s.json", "r.json", "o.json")
    )
    left, right = _record(1000, [100, 100]), _record(1000, [100])
    right["suite_sha256"] = "b" * 64
    source.write_text(json.dumps(left))
    reference.write_text(json.dumps(right))
    with pytest.raises(ValueError, match="incompatible"):
        machine_trial.compare(source, reference, report)
    right["suite_sha256"] = left["suite_sha256"]
    reference.write_text(json.dumps(right))
    with pytest.raises(ValueError, match="invalid TTE"):
        machine_trial.compare(source, reference, report)


def test_measure_runs_the_declared_recipe_on_non_linux_host(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(machine_trial.platform, "system", lambda: "Linux")
    output = tmp_path / "measure.json"
    machine_trial.measure(output)
    record = json.loads(output.read_text())
    assert record["realizations"] == 24
    assert record["seeds"] == list(
        machine_trial.load_recipe(
            machine_trial.SUITE,
            engine="python",
            workers=1,
            runs=24,
        ).seeds,
    )
    assert all(len(record["tte_ns"][method]) == 24 for method in machine_trial.METHODS)
    assert record["suite_sha256"]
    assert set(record["machine"]) == {
        "os",
        "python",
        "cpu",
        "ram_bytes",
        "cpu_clock_mhz",
    }
