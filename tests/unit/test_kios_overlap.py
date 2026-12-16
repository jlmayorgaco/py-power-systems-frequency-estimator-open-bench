"""A row index cannot substitute for the calendar of an event."""

from pathlib import Path

import pytest
from scripts.check_kios_overlap import check_overlap, verify_second

from openfreqbench.io.field_pmu import HEADER


def _record(path: Path, date: str) -> Path:
    rows = [
        ",".join([f"{date} 21:25:00.{ms:03}", *(["1"] * 24), "50", "0"])
        for ms in (0, 20, 40)
    ]
    path.write_text("\n".join([",".join(HEADER), *rows]), encoding="utf8")
    return path


def test_equal_length_and_different_calendar(tmp_path: Path) -> None:
    a = _record(tmp_path / "a.csv", "25/10/2022")
    b = _record(tmp_path / "b.csv", "14/04/2022")
    result = check_overlap(a, b)
    assert result["counts"] == [3, 3]
    assert result["common_local_timestamps"] == 0
    assert result["decision"] == "reject pairing"
    assert check_overlap(a, a)["decision"] == "check synchronization"
    with pytest.raises(ValueError, match="original"):
        verify_second(b.read_bytes())
