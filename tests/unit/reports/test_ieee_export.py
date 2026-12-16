"""Manuscript output includes vector content and escaped table fields."""

from xml.etree import ElementTree as ET

from matplotlib.figure import Figure
import pytest

from openfreqbench.reports.ieee_export import export_ieee
from openfreqbench.reports.report_model import MetricRow, ReportFigure, ReportModel


def test_vector_pdf_and_tex(tmp_path):
    fig = Figure()
    fig.subplots().plot([1, 2, 3], [0, 1, 0])
    data = ReportModel(
        "Pilot",
        "a" * 64,
        "IBR",
        {},
        (42,),
        (MetricRow(42, "EKF_A&1%", "1cy", None, 0, 10, "invalid"),),
        (ReportFigure("Tracking", fig),),
    )
    path = tmp_path / "export"
    export_ieee(data, path, width_mm=180)
    root = ET.parse(path / "figure-01.svg").getroot()
    assert root.get("width") == "180mm" and root.findall(".//{*}path")
    pdf = (path / "report.pdf").read_bytes()
    assert (
        pdf.startswith(b"%PDF")
        and pdf.rstrip().endswith(b"%%EOF")
        and pdf.count(b"/Type /Page ") >= 2
    )
    tex = (path / "scores.tex").read_text()
    assert r"EKF\_A\&1\%" in tex and "RMSE (Hz)" in tex and "--" in tex
    with pytest.raises(ValueError):
        export_ieee(data, tmp_path / "invalid", width_mm=-1)
