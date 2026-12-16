"""The single-file HTML artifact does not need a server or a running estimator."""

from dataclasses import replace

from matplotlib.figure import Figure
import pytest

from openfreqbench.reports.html_report import render_html
from openfreqbench.reports.report_model import MetricRow, ReportFigure, ReportModel


def model():
    fig = Figure()
    fig.subplots().plot([0, 1], [60, 60])
    return ReportModel(
        "A & B",
        "b" * 64,
        "<script>bad()</script>",
        {"rate": 10000},
        (12,),
        (
            MetricRow(12, "EKF", "1cy", 0.25, 8, 8, "ok"),
            MetricRow(12, "ZCD", "1cy", None, 0, 8, "invalid"),
        ),
        (ReportFigure("a < b", fig),),
    )


def test_portable_document_escapes_and_preserves_unavailable(tmp_path):
    path = tmp_path / "index.html"
    render_html(model(), path)
    html = path.read_text(encoding="utf8")
    assert "A &amp; B" in html and "data:image/png;base64," in html
    assert "0.25" in html and "Unavailable" in html and "0/8" in html
    assert "<script>" not in html and "https://" not in html
    assert "default-src 'none'" in html and "&lt;script&gt;" in html


def test_incomplete_and_invalid_models(tmp_path):
    data = model()
    render_html(replace(data, rows=(), figures=()), tmp_path / "empty.html")
    assert "Scores unavailable" in (tmp_path / "empty.html").read_text(encoding="utf8")
    with pytest.raises(ValueError, match="Duplicate"):
        replace(data, rows=data.rows * 2)
    with pytest.raises(ValueError, match="RMSE"):
        replace(data.rows[0], rmse_hz=float("nan"))
    with pytest.raises(ValueError, match="coverage"):
        replace(data.rows[1], valid=9)
