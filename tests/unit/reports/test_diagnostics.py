"""Validation and Pareto-front tests for saved-summary diagnostics."""

import csv

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from openfreqbench.reports.diagnostics import (
    deadline_miss_heatmap,
    pareto_accuracy_latency,
    queue_length_histogram,
)


def _write(path, records, *, columns=None):
    table = (
        pa.Table.from_pylist(records)
        if columns is None
        else pa.Table.from_pylist(records, schema=pa.schema(columns))
    )
    pq.write_table(table, path)


def _row(
    estimator: str,
    fe: float | None,
    tte: float | None,
    *,
    hardware: str = "cpu-a",
    status: str = "ok",
):
    return {
        "profile_id": "profile-1",
        "scenario_id": "scenario-1",
        "hardware_id": hardware,
        "policy": "fixed",
        "estimator_id": estimator,
        "fe_p95_hz": fe,
        "avg_tte_ms": tte,
        "status": status,
    }


def test_pareto_matches_manual_front_and_keeps_comparisons_separate(tmp_path) -> None:
    parquet = tmp_path / "summary.parquet"
    _write(
        parquet,
        [
            _row("A", 0.1, 5.0),
            _row("B", 0.2, 7.0),
            _row("C", 0.3, 3.0),
            _row("GPU-D", 0.15, 4.0, hardware="gpu-b"),
            _row("missing", None, 1.0),
        ],
    )
    result = pareto_accuracy_latency(parquet, tmp_path / "plots")
    assert result.status == "ok"
    assert result.frontier_by_group[("profile-1", "scenario-1", "cpu-a", "fixed")] == (
        "A",
        "C",
    )
    assert result.frontier_by_group[("profile-1", "scenario-1", "gpu-b", "fixed")] == (
        "GPU-D",
    )
    assert result.plot_path.is_file()
    points = list(csv.DictReader(result.data_csv.open(encoding="utf-8", newline="")))
    assert len(points) == 4
    row_a = next(row for row in points if row["estimator_id"] == "A")
    assert float(row_a["fe_p95_hz"]) == pytest.approx(0.1)
    assert float(row_a["avg_tte_ms"]) == pytest.approx(5.0)
    assert row_a["pareto"] == "True"
    excluded = list(
        csv.DictReader(result.excluded_csv.open(encoding="utf-8", newline="")),
    )
    assert excluded[0]["reason"] == "Accuracy or latency is missing"


def test_missing_metrics_produce_unavailable_plot_and_reason(tmp_path) -> None:
    parquet = tmp_path / "summary.parquet"
    _write(parquet, [{"estimator_id": "EKF", "rmse_hz": 0.1}])
    result = pareto_accuracy_latency(parquet, tmp_path / "unavailable")
    assert result.status == "unavailable"
    assert result.frontier_by_group == {}
    assert result.plot_path.is_file()
    excluded = list(
        csv.DictReader(result.excluded_csv.open(encoding="utf-8", newline="")),
    )
    assert "avg_tte_ms" in excluded[0]["reason"]


def test_duplicate_method_rows_exclude_the_comparison_group(tmp_path) -> None:
    parquet = tmp_path / "summary.parquet"
    _write(parquet, [_row("A", 0.1, 1.0), _row("A", 0.2, 2.0)])
    result = pareto_accuracy_latency(parquet, tmp_path / "duplicates")
    assert result.status == "unavailable"
    assert result.frontier_by_group == {}
    assert (
        list(csv.DictReader(result.data_csv.open(encoding="utf-8", newline=""))) == []
    )
    excluded = list(
        csv.DictReader(result.excluded_csv.open(encoding="utf-8", newline="")),
    )
    assert len(excluded) == 2
    assert all("Duplicate estimator" in row["reason"] for row in excluded)


def _heatmap_row(snr: float, rocof: float, miss: float, *, estimator: str = "EKF"):
    return {
        "profile_id": "profile-1",
        "scenario_id": "noise-ramp",
        "hardware_id": "cpu-a",
        "policy": "fixed",
        "estimator_id": estimator,
        "snr_db": snr,
        "rocof_hz_per_s": rocof,
        "deadline_miss_rate": miss,
    }


def test_heatmap_has_fixed_normalization_and_expected_2d_grid(tmp_path) -> None:
    path = tmp_path / "heatmap.parquet"
    records = [
        _heatmap_row(snr, rocof, (snr + rocof) / 100)
        for rocof in (1.0, 2.0)
        for snr in (10.0, 20.0, 30.0)
    ]
    table = pa.Table.from_pylist(records).replace_schema_metadata(
        {b"experiment_id": b"pilot-1", b"scenario_id": b"noise-ramp"},
    )
    pq.write_table(table, path)
    result = deadline_miss_heatmap(path, tmp_path / "heatmap")
    assert result.status == "ok"
    assert result.normalization == (0.0, 1.0)
    assert result.matrix_shapes[
        ("profile-1", "noise-ramp", "EKF", "cpu-a", "fixed")
    ] == (2, 3)
    assert "pilot-1" in result.title and "noise-ramp" in result.title
    assert result.plot_path.is_file()
    points = list(csv.DictReader(result.data_csv.open(encoding="utf-8", newline="")))
    assert len(points) == 6
    assert {row["deadline_miss_rate"] for row in points} == {
        "0.11",
        "0.21",
        "0.31",
        "0.12",
        "0.22",
        "0.32",
    }


def test_heatmap_log_axes_requires_positive_coordinates_and_missing_inputs_are_visible(
    tmp_path,
) -> None:
    path = tmp_path / "heatmap.parquet"
    _write(path, [_heatmap_row(0.0, -1.0, 0.25)])
    result = deadline_miss_heatmap(path, tmp_path / "log", log_axes=True)
    assert result.status == "unavailable"
    exclusion = list(
        csv.DictReader(result.excluded_csv.open(encoding="utf-8", newline="")),
    )
    assert any("Log axes require positive" in row["reason"] for row in exclusion)
    missing_path = tmp_path / "missing.parquet"
    _write(missing_path, [{"estimator_id": "EKF", "deadline_miss_rate": 0.1}])
    missing = deadline_miss_heatmap(missing_path, tmp_path / "missing")
    assert missing.status == "unavailable"
    missing_rows = list(
        csv.DictReader(missing.excluded_csv.open(encoding="utf-8", newline="")),
    )
    assert any(
        "snr_db" in row["reason"] and "rocof_hz_per_s" in row["reason"]
        for row in missing_rows
    )


def test_heatmap_rejects_non_boolean_log_option(tmp_path) -> None:
    path = tmp_path / "heatmap.parquet"
    _write(path, [_heatmap_row(1, 1, 0.5)])
    with pytest.raises(ValueError, match="log_axes"):
        deadline_miss_heatmap(path, tmp_path / "bad", log_axes=1)  # type: ignore[arg-type]


def _queue_row(
    value,
    *,
    scenario="scenario-a",
    hardware="cpu-a",
    policy="fixed",
    status="ok",
):
    return {
        "scenario_id": scenario,
        "hardware_id": hardware,
        "policy": policy,
        "estimator_id": "EKF",
        "queue_len": value,
        "status": status,
    }


def test_queue_histogram_has_stable_bins_mean_median_and_total(tmp_path) -> None:
    path = tmp_path / "queue.parquet"
    _write(path, [_queue_row(value) for value in (0, 1, 2, 65, 70)])
    result = queue_length_histogram(path, tmp_path / "queue")
    key = ("scenario-a", "EKF", "cpu-a", "fixed")
    counts = result.counts_by_group[key]
    assert len(counts) == 66
    assert sum(counts) == result.total_frames == 5
    assert counts[0] == counts[1] == counts[2] == 1
    assert counts[65] == 2
    assert result.mean_by_group[key] == pytest.approx(27.6)
    assert result.median_by_group[key] == 2.0
    assert result.plot_path.is_file()
    csv_rows = list(csv.DictReader(result.data_csv.open(encoding="utf-8", newline="")))
    assert len(csv_rows) == 66
    assert sum(int(row["count"]) for row in csv_rows) == 5
    assert csv_rows[-1]["bin"] == ">64"


def test_queue_histogram_keeps_profiles_separate_and_excludes_bad_frames(
    tmp_path,
) -> None:
    path = tmp_path / "queue.parquet"
    _write(
        path,
        [
            _queue_row(1),
            _queue_row(2),
            _queue_row(-1),
            _queue_row(9, status="incomplete"),
            _queue_row(3, scenario="scenario-b", hardware="gpu-b", policy="fixed"),
        ],
    )
    result = queue_length_histogram(path, tmp_path / "filtered")
    assert result.total_frames == 3
    assert len(result.counts_by_group) == 2
    excluded = list(
        csv.DictReader(result.excluded_csv.open(encoding="utf-8", newline="")),
    )
    assert len(excluded) == 2
    assert any("nonnegative integer" in row["reason"] for row in excluded)
    assert any("incomplete" in row["reason"] for row in excluded)


def test_queue_histogram_does_not_infer_missing_queue_data(tmp_path) -> None:
    path = tmp_path / "queue-missing.parquet"
    _write(path, [{"scenario_id": "case", "estimator_id": "EKF"}])
    result = queue_length_histogram(path, tmp_path / "missing-queue")
    assert result.status == "unavailable" and result.total_frames == 0
    reason = next(
        csv.DictReader(result.excluded_csv.open(encoding="utf-8", newline="")),
    )["reason"]
    assert "queue_len" in reason
