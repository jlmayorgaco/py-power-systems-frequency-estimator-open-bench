"""Tests for aligned event trace figures."""

import csv
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from openfreqbench.reports.panel_trace import _draw, _load, render_trace


def _fixture(folder: Path) -> None:
    methods = ["EKF", "SOGI-FLL", "TFT", "IPDFT", "Prony", "Other"]
    (folder / "plan.json").write_text(
        json.dumps({"settings": [{"estimator": method} for method in methods]}),
        encoding="utf-8",
    )
    with (folder / "trace.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["case", "block", "time_ms", "voltage_pu", "reference_hz", *methods],
        )
        for case in ("F34", "F35"):
            for t in (-20, -10, 0, 10, 50, 100, 250, 500):
                writer.writerow([case, 0, t, 0.5, 60, 60, 61, 58, 62, 160, ""])


def test_trace_render_and_extent(tmp_path: Path) -> None:
    _fixture(tmp_path)
    data = _load(tmp_path)
    assert np.isnan(data["F34"]["Other"]).all()
    figure = _draw(data)
    assert len(figure.axes) == 10
    assert figure.axes[-2].get_ylim()[1] > 100
    render_trace(tmp_path)
    svg = tmp_path / "figures" / "event.svg"
    pdf = tmp_path / "figures" / "event.pdf"
    assert ET.parse(svg).getroot().findall(".//{http://www.w3.org/2000/svg}text")
    assert "F34" in svg.read_text(encoding="utf-8")
    assert b"dc:date" not in svg.read_bytes()
    assert pdf.read_bytes().startswith(b"%PDF")


def test_trace_rejects_unaligned_time(tmp_path: Path) -> None:
    _fixture(tmp_path)
    trace = tmp_path / "trace.csv"
    trace.write_text(
        trace.read_text(encoding="utf-8").replace("F34,0,-10,", "F34,0,-20,"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="strictly increasing"):
        _load(tmp_path)
