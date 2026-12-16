from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import pytest

from openfreqbench.io.field_pmu import Frame, iter_pmu

HEADER = [
    "Timestamp",
    "VA:Magnitude",
    "VA:Angle",
    "VB:Magnitude",
    "VB:Angle",
    "VC:Magnitude",
    "VC:Angle",
    "IA:Magnitude",
    "IA:Angle",
    "IB:Magnitude",
    "IB:Angle",
    "IC:Magnitude",
    "IC:Angle",
    "VA:Magnitude",
    "VA:Angle",
    "VB:Magnitude",
    "VB:Angle",
    "VC:Magnitude",
    "VC:Angle",
    "IA:Magnitude",
    "IA:Angle",
    "IB:Magnitude",
    "IB:Angle",
    "IC:Magnitude",
    "IC:Angle",
    "Frequency",
    "Dfrequency",
]


def _row(timestamp: str = "01/02/2024 12:00:00.000") -> list[str]:
    row = [timestamp, *(["1", "0"] * 12), "60", "0"]
    row[1:3] = ["230.5", "-180"]
    row[13:15] = ["999", "12"]
    return row


def _write(path: Path, rows: list[list[str]], header: list[str] = HEADER) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def test_reads_first_group_and_preserves_gaps_as_naive_times(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "synthetic.csv",
        [
            _row(),
            _row("01/02/2024 12:00:00.250"),
        ],
    )
    frames = list(iter_pmu(path))
    assert frames == [
        Frame(datetime(2024, 2, 1, 12), 230.5, -180.0, 60.0),
        Frame(datetime(2024, 2, 1, 12, 0, 0, 250000), 230.5, -180.0, 60.0),
    ]
    assert frames[0].timestamp.tzinfo is None


def test_rejects_header_collisions_and_incomplete_files(tmp_path: Path) -> None:
    wrong = HEADER.copy()
    wrong[1] = "VA:Angle"
    for header in (wrong, HEADER[:-1], [*HEADER, "Frequency"]):
        path = _write(tmp_path / "bad.csv", [_row()], header)
        with pytest.raises(ValueError, match="header"):
            list(iter_pmu(path))
    path = _write(tmp_path / "empty.csv", [])
    with pytest.raises(ValueError, match="no data rows"):
        list(iter_pmu(path))
    path = _write(tmp_path / "short.csv", [_row()[:-1]])
    with pytest.raises(ValueError, match="27 columns"):
        list(iter_pmu(path))


@pytest.mark.parametrize(
    ("index", "value"),
    [
        (0, "1/02/2024 12:00:00.000"),
        (0, "31/02/2024 12:00:00.000"),
        (0, "01/02/2024 12:00:00.000Z"),
        (1, "0"),
        (1, "-1"),
        (2, "180.01"),
        (2, "-180.01"),
        (25, "0"),
        (25, "-1"),
        (25, "nan"),
        (26, "inf"),
        (8, ""),
    ],
)
def test_rejects_invalid_rows(tmp_path: Path, index: int, value: str) -> None:
    row = _row()
    row[index] = value
    with pytest.raises(ValueError, match="Line 2"):
        list(iter_pmu(_write(tmp_path / "bad.csv", [row])))


@pytest.mark.parametrize(
    "second",
    ["01/02/2024 12:00:00.000", "01/02/2024 11:59:59.999"],
)
def test_streaming_rejects_duplicate_or_reordered_timestamps(
    tmp_path: Path,
    second: str,
) -> None:
    frames = iter_pmu(_write(tmp_path / "order.csv", [_row(), _row(second)]))
    assert next(frames).frequency_hz == 60
    with pytest.raises(ValueError, match="strictly increase"):
        next(frames)
