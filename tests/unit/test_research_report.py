"""Research report artifacts and failure disclosure."""

from pathlib import Path

import numpy as np
import pytest

from openfreqbench.application.research_types import Trial
from openfreqbench.reports.research import render_report


def example() -> Trial:
    t = np.arange(0.48, 0.66, 0.0001)
    ref = np.full(t.shape, 60.0)
    pred = np.tile(ref, (3, 1))
    pred[0] = np.nan
    return Trial(
        "IBR_Fault_v1",
        42,
        "abc",
        t,
        np.sin(2 * np.pi * 60 * t),
        ref,
        pred,
        ("missing", None, None),
    )


def test_report_discloses_missing_and_escapes(tmp_path: Path) -> None:
    rows = [
        {
            "scenario": "<script>alert(1)</script>",
            "seed": 42,
            "window": "1cy",
            "method": "Candidate",
            "expected": 10,
            "valid": 0,
            "common": 0,
            "rmse_mhz": None,
            "reason": "<img onerror=bad>",
        },
    ]
    summary = [
        {
            "scenario": "IBR_Fault_v1",
            "window": "1cy",
            "baseline": "EKF_Freq",
            "status": "withheld",
            "planned": 1,
            "eligible": 0,
            "min_coverage": 0,
            "candidate_mhz": None,
            "baseline_mhz": None,
            "delta_mhz": None,
            "low_mhz": None,
            "high_mhz": None,
        },
    ]
    render_report(
        tmp_path,
        {"mode": "<offline>", "method_sha256": "x" * 200},
        rows,
        summary,
        example(),
    )
    html = (tmp_path / "index.html").read_text(encoding="utf8")
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "&lt;img onerror=bad&gt;" in html
    assert "Unavailable" in html and "withheld" in html and "0.000%" in html
    for name in ("voltage", "tracking", "effects"):
        assert (
            (tmp_path / "figures" / f"{name}.svg")
            .read_text(encoding="utf8")
            .startswith("<?xml")
        )
        assert (tmp_path / "figures" / f"{name}.pdf").read_bytes().startswith(b"%PDF")


def test_bad_example_rejected(tmp_path: Path) -> None:
    trial = example()
    broken = Trial(
        trial.scenario,
        trial.seed,
        trial.signal_sha256,
        trial.time,
        trial.voltage,
        trial.reference,
        trial.predictions[:2],
        trial.reasons,
    )
    with pytest.raises(ValueError, match="sample axis"):
        render_report(tmp_path, {}, [], [], broken)


def test_diagnostic_interval_withheld(tmp_path: Path) -> None:
    summary = [
        {
            "scenario": "IBR_Fault_v1",
            "window": "100ms",
            "baseline": "ZeroCrossing",
            "status": "diagnostic",
            "planned": 2,
            "eligible": 2,
            "min_coverage": 1,
            "candidate_mhz": 2,
            "baseline_mhz": 3,
            "delta_mhz": -1,
            "low_mhz": None,
            "high_mhz": None,
        },
    ]
    render_report(tmp_path, {"mode": "streaming"}, [], summary, example())
    html = (tmp_path / "index.html").read_text(encoding="utf8")
    assert "diagnostic" in html and "-1" in html and "Unavailable" in html
    assert "No intervals available" in (tmp_path / "figures" / "effects.svg").read_text(
        encoding="utf8",
    )
