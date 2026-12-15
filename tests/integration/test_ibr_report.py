"""The pilot report is reproducible from stored evidence only."""

import csv
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
REPORT = runpy.run_path(str(EXAMPLES / "paired_ibr_report.py"))


def test_difference_is_paired_and_missing_values_reduce_coverage():
    rows = [
        {
            "seed": s,
            "signal_sha256": str(s),
            "key": "100ms",
            "method": m,
            "rmse_hz": v,
            "status": "ok",
        }
        for s, z, e in [(3, 1, 4), (1, 5, 3), (2, 7, 10)]
        for m, v in (("ZeroCrossing", z), ("EKF_Freq", e))
    ]
    rows.append(dict(rows[0], seed=4, signal_sha256="4", status="invalid", rmse_hz=""))
    result = REPORT["summarize"](reversed(rows), [1, 2, 3, 4])
    assert result["100ms"]["planned"] == 4
    assert result["100ms"]["pairs"] == 3
    assert result["100ms"]["p05_median_p95_hz"][1] == 3
    assert result["1cy"]["p05_median_p95_hz"] is None
    with pytest.raises(ValueError, match="Duplicate"):
        REPORT["summarize"]([*rows, rows[1]], [1, 2, 3, 4])
    rows[1]["signal_sha256"] = "wrong"
    with pytest.raises(ValueError, match="Mismatched"):
        REPORT["summarize"](rows, [1, 2, 3, 4])


def test_python_export_and_redraw_without_estimator(tmp_path, monkeypatch):
    folder = tmp_path / "pilot"
    producer = runpy.run_path(str(EXAMPLES / "paired_ibr.py"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["paired_ibr", "--runs", "1", "--bundle", str(folder)],
    )
    producer["main"]()
    csv_path = folder / "windows.csv"
    with csv_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 6 and all(r["backend"] == "python-sample" for r in rows)
    monkeypatch.setattr(sys, "argv", ["paired_ibr_report", str(folder)])
    monkeypatch.setattr(
        "openfreqbench.runners.paired.run_registered_pairs",
        lambda *_: pytest.fail("rerun"),
    )
    REPORT["main"]()
    assert (folder / "diagnostic.png").read_bytes().startswith(b"\x89PNG")
    assert (folder / "diagnostic.pdf").read_bytes().startswith(b"%PDF")
    result = json.loads((folder / "paired.json").read_text(encoding="utf-8"))
    par, trace, data = REPORT["read_bundle"](folder)
    assert data == result
    assert (
        result["100ms"]["p05_median_p95_hz"][1]
        < 0
        < result["150-500ms"]["p05_median_p95_hz"][1]
    )
    trace["EKF_Freq_valid"][5000] = False
    fig = REPORT["draw"](par, trace, data)
    ekf = next(line for line in fig.axes[1].lines if line.get_label() == "EKF")
    assert np.isnan(ekf.get_ydata()[5000])
    csv_path.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="Checksum"):
        REPORT["read_bundle"](folder)
