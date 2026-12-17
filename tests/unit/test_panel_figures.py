"""Tests for the publication figures and complete-pair timing counts."""

import csv
from itertools import combinations
from pathlib import Path
import xml.etree.ElementTree as ET

from openfreqbench.reports.panel_figures import _timing_counts, render_figures


def _write_fixture(folder: Path) -> tuple[list[str], list[dict[str, str]]]:
    methods = [f"Method {i:02}" for i in range(16)]
    cases = [f"F{i:02}" for i in range(1, 41)] + ["N01", "N02", "N03", "H01", "H02"]
    with (folder / "cells.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "case",
                "estimator",
                "post",
                "onset",
                "pre",
                "late",
                "early",
                "recovery",
                "post_shared",
                "eligible",
            ],
        )
        writer.writeheader()
        for i, case in enumerate(cases):
            for j, method in enumerate(methods):
                value = (
                    ""
                    if (i, j) == (0, 0)
                    else 0 if (i, j) == (0, 1) else (i + 1) * (j + 1)
                )
                writer.writerow(
                    dict(
                        case=case,
                        estimator=method,
                        post=value,
                        eligible=59 if (i, j) == (1, 0) else 60,
                    ),
                )
    rows = []
    for case in cases[:40]:
        for fps in (50, 100):
            for i, (a, b) in enumerate(combinations(methods, 2)):
                rows.append(
                    dict(
                        case=case,
                        fps=str(fps),
                        a=a,
                        b=b,
                        status="ok",
                        reversal=str(int(i < 8)),
                        margin10=str(int(i < 3)),
                    ),
                )
    with (folder / "timing.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return methods, rows


def test_timing_counts_require_complete_valid_pairs(tmp_path: Path) -> None:
    methods, rows = _write_fixture(tmp_path)
    counts = _timing_counts(rows, methods)
    assert counts["F01", 50] == (8, 3)
    rows[0]["status"] = "withheld"
    rows.pop()
    counts = _timing_counts(rows, methods)
    assert counts["F01", 50] is None
    assert counts["F40", 100] is None
    assert counts["F01", 100] == (8, 3)


def test_render_figures_svg_pdf(tmp_path: Path) -> None:
    _write_fixture(tmp_path)
    (tmp_path / "figures").mkdir()
    render_figures(tmp_path)
    for name in ("atlas", "noise", "timing"):
        svg = tmp_path / "figures" / f"{name}.svg"
        pdf = tmp_path / "figures" / f"{name}.pdf"
        root = ET.parse(svg).getroot()
        assert root.findall(".//{http://www.w3.org/2000/svg}text")
        assert pdf.read_bytes().startswith(b"%PDF")
        assert b"dc:date" not in svg.read_bytes()
    atlas = (tmp_path / "figures" / "atlas.svg").read_text(encoding="utf-8")
    assert "F01" in atlas and "F40" in atlas and "Post-event RMSE" in atlas
    assert "\u00d7" in atlas
