"""Offline checks for archived hybrid diagnostics."""

import csv
from pathlib import Path

import numpy as np
import pytest
from scripts.hybrid_diagnostic import (
    DEFAULT_RECORDS,
    METHODS,
    OFFSETS,
    SLOPES,
    STARTS,
    fixed_convex_bound,
    load_records,
    summarize,
)


def _rows(study: str) -> list[dict[str, str | float | int]]:
    rows = []
    count = 32 if study == "adaptive" else 48
    for snr, start in STARTS[study].items():
        for index in range(count):
            truth = 60.0 + (
                OFFSETS[index % 4] if study == "adaptive" else OFFSETS[index // 12]
            )
            row: dict[str, str | float | int] = {
                "seed": start + index,
                "design_snr_db": snr,
                "true_frequency_hz": truth,
                "true_slope_hz_s": (
                    "" if study == "adaptive" else SLOPES[(index // 4) % 3]
                ),
                "represented_time_s": 0.74995,
                "estimated_snr_db": snr,
                "band_db": snr,
                "observed_rocof_hz_s": "" if study == "adaptive" else 0.1,
                "blend_hz": truth,
                "uniform_hz": truth if study == "ramp" else "",
            }
            for method, delta in zip(METHODS, (-0.1, 0.0, 0.1), strict=True):
                row[f"{method}_hz"] = truth + delta
                row[f"{method}_corrected_hz"] = truth + delta
                row[f"{method}_weight"] = 1 / 3
            rows.append(row)
    return rows


def _write(path: Path, rows: list[dict[str, str | float | int]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("study,count", [("adaptive", 96), ("ramp", 144)])
def test_valid_complete_protocol(tmp_path: Path, study: str, count: int) -> None:
    path = tmp_path / "records.csv"
    _write(path, _rows(study))
    records = load_records(path, study)
    assert len(records) == count
    summary = summarize([record for record in records if record["snr"] == 10])
    assert summary["recorded"]["blend_mae_hz"] == pytest.approx(0)
    assert (
        summary["post_hoc_fixed_convex_bound"]["raw"]["minimum_fixed_convex_mae_hz"]
        < 1e-10
    )


@pytest.mark.parametrize(
    "field,value,match",
    [
        ("seed", 961005, "duplicate"),
        ("design_snr_db", 20, "design SNR"),
        ("true_frequency_hz", 60, "frequency"),
        ("estimated_snr_db", float("nan"), "non-finite"),
        ("band_db", 30, "band"),
        ("FFTPeak_weight", -0.1, "weights"),
        ("blend_hz", 65, "blend"),
    ],
)
def test_invalid_records_are_rejected(
    tmp_path: Path,
    field: str,
    value: float,
    match: str,
) -> None:
    rows = _rows("adaptive")
    rows[0][field] = value
    path = tmp_path / "records.csv"
    _write(path, rows)
    with pytest.raises(ValueError, match=match):
        load_records(path, "adaptive")


def test_missing_coverage_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "records.csv"
    _write(path, _rows("ramp")[:-1])
    with pytest.raises(ValueError, match="missing 1"):
        load_records(path, "ramp")


@pytest.mark.parametrize("study,expected", [("adaptive", -0.11258), ("ramp", -0.07673)])
def test_archived_twenty_db_results_are_separate_from_hindsight(
    study: str,
    expected: float,
) -> None:
    rows = load_records(DEFAULT_RECORDS / f"hybrid-{study}.csv", study)
    result = summarize([row for row in rows if row["snr"] == 20])
    measured = result["recorded"]["raw"]["blend_gain_vs_best"]
    bound = result["post_hoc_fixed_convex_bound"]["raw"]
    assert measured == pytest.approx(expected, abs=1e-5)
    assert measured < bound["maximum_gain_vs_best_individual"] < 0.05
    assert bound["pll_ekf_error_correlation"] > 0.9


@pytest.mark.parametrize(
    "data",
    ["seed,seed\n1,2", "seed,a\n961001", "seed,a\n961001,1,2"],
)
def test_rejects_ambiguous_csv(tmp_path: Path, data: str) -> None:
    path = tmp_path / "invalid.csv"
    path.write_text(data, encoding="utf8")
    with pytest.raises(ValueError, match=r"header|fields"):
        load_records(path, "adaptive")


def test_bound_uses_signed_errors_and_rejects_nonfinite() -> None:
    assert fixed_convex_bound(
        np.array([[1.0, -1.0, 5.0], [-1.0, 1.0, 5.0]]),
    ) == pytest.approx(0)
    with pytest.raises(ValueError, match="finite"):
        fixed_convex_bound(np.array([[1.0, float("nan"), 0.0]]))
