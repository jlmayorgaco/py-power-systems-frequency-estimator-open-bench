from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from scripts.audit_pmu_record import HEADER, audit, check_summary, statistics_mhz


def _record(path: Path, offsets: list[int], angles: list[float] | None = None) -> Path:
    start = datetime(2024, 1, 1)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(HEADER)
        for i, offset in enumerate(offsets):
            timestamp = start + timedelta(milliseconds=offset)
            angle = (
                ((179 + 45 * offset / 1000 + 180) % 360 - 180)
                if angles is None
                else angles[i]
            )
            row = [
                timestamp.strftime("%d/%m/%Y %H:%M:%S.%f")[:-3],
                *(["1", "0"] * 12),
                "50.125",
                "0",
            ]
            row[2] = str(angle)
            writer.writerow(row)
    return path


def test_wrapped_linear_phase_and_gap_accounting(tmp_path: Path) -> None:
    path = _record(tmp_path / "synthetic.csv", list(range(0, 280, 20)))
    result = audit(path, expected_sha256=None)
    assert result["pairs"] == 9
    assert len(result["boundary_midpoints_without_support"]) == 4
    for method in result["methods"].values():
        assert max(abs(value) for value in method.values()) < 1e-8
    gap = _record(tmp_path / "gap.csv", [n for n in range(0, 280, 20) if n != 120])
    result = audit(gap, expected_sha256=None)
    assert result["missing_intervals"][0]["missing_frames"] == 1
    assert result["excluded_windows"] == 5
    assert result["pairs"] == 3


@pytest.mark.parametrize(
    "offsets",
    [
        [0, 20, 20, 60, 80, 100],
        [0, 20, 10, 60, 80, 100],
        [0, 20, 41, 60, 80, 100],
    ],
)
def test_rejects_invalid_timing(tmp_path: Path, offsets: list[int]) -> None:
    with pytest.raises(ValueError):
        audit(_record(tmp_path / "bad.csv", offsets), expected_sha256=None)


def test_rejects_ambiguous_phase_and_wrong_hash(tmp_path: Path) -> None:
    path = _record(tmp_path / "bad.csv", list(range(0, 120, 20)), [0, 180, 0, 0, 0, 0])
    with pytest.raises(ValueError, match="SHA-256"):
        audit(path)
    with pytest.raises(ValueError, match="Ambiguous"):
        audit(path, expected_sha256=None)


def test_summary_comparison_and_quantile(tmp_path: Path) -> None:
    import numpy as np

    assert statistics_mhz(np.array([-1.0, 2.0]))["p95_abs_mhz"] == pytest.approx(1.95)
    result = audit(_record(tmp_path / "ok.csv", list(range(0, 140, 20))), None)
    check_summary(result, {"summary": result})
    bad = {
        **result,
        "methods": {
            **result["methods"],
            "increment": {
                **result["methods"]["increment"],
                "bias_mhz": 1.0,
            },
        },
    }
    with pytest.raises(ValueError, match=r"increment\.bias_mhz"):
        check_summary(result, bad)
