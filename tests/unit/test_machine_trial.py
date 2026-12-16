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


def _calibrated_record(
    times: list[int],
    calibration_times: list[int],
) -> dict[str, object]:
    record = _record(1000, times)
    record["calibration"] = {
        "schema": machine_trial.CALIBRATION_SCHEMA,
        "seeds": [44, 45],
        "samples_per_run": 16000,
        "frequency_hz": 60,
        "noise_std_pu": 0.005,
        "order": "alternating phase and method order per realization",
        "tte_ns": {"ZeroCrossing": calibration_times},
    }
    return record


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
    calibration = record["calibration"]
    assert not set(calibration["seeds"]) & set(record["seeds"])
    assert calibration["samples_per_run"] == 16000
    assert all(
        len(calibration["tte_ns"][method]) == 24 for method in machine_trial.METHODS
    )
    assert all(
        calibration["samples_per_s"][method] > 0 for method in machine_trial.METHODS
    )


@pytest.mark.parametrize(
    "source_time,status",
    [(45, "pass"), (55, "pass"), (56, "fail")],
)
def test_calibration_verdict_at_exact_ten_percent(
    tmp_path,
    source_time,
    status,
) -> None:
    source, reference, report = (
        tmp_path / name for name in ("s.json", "r.json", "o.json")
    )
    source.write_text(json.dumps(_calibrated_record([source_time] * 2, [100] * 2)))
    reference.write_text(json.dumps(_calibrated_record([100] * 2, [200] * 2)))
    machine_trial.compare(source, reference, report)
    result = json.loads(report.read_text())
    assert result["calibration"]["status"] == status
    assert result["calibration"]["methods"]["ZeroCrossing"]["status"] == status
    assert result["methods"]["ZeroCrossing"]["status"] == "fail"


def test_calibration_rejects_invalid_and_incompatible_records(tmp_path) -> None:
    source, reference, report = (
        tmp_path / name for name in ("s.json", "r.json", "o.json")
    )
    left = _calibrated_record([100, 100], [100, 100])
    right = _calibrated_record([100, 100], [100, 100])
    source.write_text(json.dumps(left))
    right["calibration"]["seeds"] = [42, 45]
    reference.write_text(json.dumps(right))
    with pytest.raises(ValueError, match="overlapping"):
        machine_trial.compare(source, reference, report)
    right["calibration"]["seeds"] = [46, 47]
    reference.write_text(json.dumps(right))
    with pytest.raises(ValueError, match="incompatible calibration"):
        machine_trial.compare(source, reference, report)
    right["calibration"]["seeds"] = [44, 45]
    right["calibration"]["tte_ns"]["ZeroCrossing"] = [0, 100]
    reference.write_text(json.dumps(right))
    with pytest.raises(ValueError, match="positive integer durations"):
        machine_trial.compare(source, reference, report)


def test_legacy_record_has_inconclusive_calibration(tmp_path) -> None:
    source, reference, report = (
        tmp_path / name for name in ("s.json", "r.json", "o.json")
    )
    source.write_text(json.dumps(_record(1000, [100, 100])))
    reference.write_text(json.dumps(_calibrated_record([100, 100], [100, 100])))
    machine_trial.compare(source, reference, report)
    result = json.loads(report.read_text())
    assert result["methods"]["ZeroCrossing"]["status"] == "pass"
    assert result["calibration"]["status"] == "inconclusive"
