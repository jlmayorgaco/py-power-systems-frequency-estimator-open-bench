"""Audit recorded measurements without hardware-dependent timing assertions on CI."""

from copy import deepcopy
import json
from pathlib import Path
from statistics import median

import pytest


def _check(data):
    if len(data["parity"]) != 14 or any(
        max([p["max_score_error_hz"], *p["max_trace_error_hz"].values()]) > 1e-8
        for p in data["parity"]
    ):
        raise ValueError("Ineligible numerical discrepancy")
    speed = {}
    for arm in ("python", "cpp1", "cpp4"):
        rows = [r for r in data["rows"] if r["arm"] == arm and r["iteration"] > 0]
        assert sorted(r["iteration"] for r in rows) == list(range(1, 7))
        assert max(r["peak_rss_bytes"] for r in rows) < 1024**3
        score = median(r["total_s"] for r in rows)
        assert score == data["medians"][arm]["total_s"]
        speed[arm] = data["medians"]["python"]["total_s"] / score
    return speed


def test_complete_task_and_parity_gate():
    path = Path(__file__).parents[2] / "docs/next/acceleration_windows.json"
    data = json.loads(path.read_text(encoding="utf8"))
    speed = _check(data)
    assert speed["cpp1"] > 2 and speed["cpp4"] > 2
    invalid = deepcopy(data)
    invalid["parity"][0]["max_trace_error_hz"]["EKF_Freq"] = 0.1
    with pytest.raises(ValueError, match="discrepancy"):
        _check(invalid)
