"""Exercise the SDK IBR report using saved, synthetic evidence."""

import csv
import json

import numpy as np
import pytest

from openfreqbench.plotting.ibr import draw
from openfreqbench.reports.ibr import render_report
from openfreqbench.stats.ibr import summarize


def _evidence(mode):
    params = {
        "mode": mode,
        "event_s": 0.5,
        "nominal_hz": 60.0,
        "sag_pu": 0.75,
        "phase_jump_rad": np.pi / 4,
        "dc_pu": 0.15,
        "dc_tau_s": 0.03,
        "rocof_hz_s": -2.0 if mode == "ramp" else None,
        "post_hz": None if mode == "ramp" else 58.0,
    }
    t = np.arange(10000) / 10000
    elapsed = np.maximum(t - params["event_s"], 0)
    reference = 60 - 2 * elapsed if mode == "ramp" else np.where(t >= 0.5, 58, 60)
    trace = {
        "seed": 11,
        "t": t,
        "v": np.sin(2 * np.pi * 60 * t),
        "reference": reference,
        "ZeroCrossing": reference + 0.2,
        "EKF_Freq": reference - 0.1,
        "ZeroCrossing_valid": np.ones(t.size, dtype=bool),
        "EKF_Freq_valid": np.ones(t.size, dtype=bool),
    }
    trace["EKF_Freq_valid"][5000] = False
    rows = [
        {
            "seed": str(seed),
            "key": key,
            "method": method,
            "signal_sha256": str(seed),
            "status": "ok",
            "rmse_hz": str(value),
        }
        for seed in (11, 12)
        for key in ("1cy", "50ms", "80ms", "100ms", "150-500ms")
        for method, value in (("ZeroCrossing", 0.3), ("EKF_Freq", 0.1))
    ]
    return params, trace, rows


@pytest.mark.parametrize("mode", ["ramp", "step"])
def test_report_from_saved_evidence(tmp_path, mode):
    params, trace, rows = _evidence(mode)
    rows[-1].update(status="invalid", rmse_hz="")
    out = tmp_path / "existing"
    out.mkdir()
    render_report(
        out,
        params=params,
        trace=trace,
        rows=rows,
        seeds=[11, 12],
        provenance={
            "experiment_id": "<script>alert(1)</script>",
            "backend": "local",
            "workers": 1,
            "plan_sha256": "abc",
            "version": "1",
        },
    )
    for name, signature in (
        ("diagnostic.png", b"\x89PNG"),
        ("diagnostic.pdf", b"%PDF"),
        ("diagnostic.svg", b"<?xml"),
    ):
        assert (out / name).read_bytes().startswith(signature)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "data:image/png;base64," in html
    assert "https://" not in html
    summary = json.loads((out / "paired.json").read_text(encoding="utf-8"))
    assert summary["150-500ms"]["pairs"] == 1
    assert summary["150-500ms"]["methods"]["EKF_Freq"]["valid"] == 1
    assert summary["50ms"]["p05_median_p95_hz"][1] == pytest.approx(-0.2)
    with (out / "window_analysis.csv").open(encoding="utf-8", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 15
    fig = draw(params, trace, summary)
    line = next(line for line in fig.axes[1].lines if line.get_label() == "EKF")
    assert np.isnan(line.get_ydata()[5000])


def test_missing_pairs_and_invalid_evidence():
    params, trace, rows = _evidence("ramp")
    summary = summarize([], [11, 12])
    assert summary["1cy"]["pairs"] == 0
    assert summary["1cy"]["p05_median_p95_hz"] is None
    fig = draw(params, trace, summary)
    assert any(text.get_text() == "No valid pairs" for text in fig.axes[2].texts)
    with pytest.raises(ValueError, match="Duplicate"):
        summarize([rows[0], rows[0]], [11, 12])
    with pytest.raises(ValueError, match="Mismatched"):
        summarize([rows[0], dict(rows[1], signal_sha256="different")], [11, 12])
    with pytest.raises(ValueError, match="Invalid RMSE"):
        summarize([dict(rows[0], rmse_hz="nan")], [11, 12])
    with pytest.raises(ValueError, match="length mismatch"):
        draw(params, dict(trace, EKF_Freq=np.zeros(2)), summary)


def test_report_renders_supplied_bootstrap_without_recomputing(tmp_path):
    params, trace, rows = _evidence("ramp")
    supplied = {
        "100ms": {
            "mean_hz": -0.123,
            "low_hz": -0.456,
            "high_hz": 0.078,
            "planned": 9,
            "observed": 7,
            "eligible": 5,
            "private_note": "DO_NOT_RENDER",
        },
        "<missing>": {
            "mean_hz": None,
            "low_hz": None,
            "high_hz": None,
            "planned": 9,
            "observed": 0,
            "eligible": 0,
        },
    }
    render_report(
        tmp_path,
        params=params,
        trace=trace,
        rows=rows,
        seeds=[11, 12],
        provenance={"bootstrap": supplied},
    )
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Paired bootstrap" in html and "2,000 resamples by seed" in html
    assert "-0.123" in html and "-0.456" in html and "+0.078" in html
    assert "&lt;missing&gt;" in html and "Unavailable" in html
    assert "DO_NOT_RENDER" not in html


def test_single_central_window_replaces_default_intermediate_window():
    params, trace, rows = _evidence("ramp")
    selected = [row for row in rows if row["key"] in ("1cy", "50ms", "150-500ms")]
    summary = summarize(selected, [11, 12])
    assert list(summary) == ["1cy", "50ms", "150-500ms"]
    fig = draw(params, trace, summary)
    assert [tick.get_text() for tick in fig.axes[2].get_yticklabels()] == [
        "First cycle",
        "First 50 ms",
        "150-500 ms",
    ]
    partial = summarize([row for row in rows if row["key"] == "100ms"], [11, 12])
    assert list(partial) == ["1cy", "100ms", "150-500ms"]
