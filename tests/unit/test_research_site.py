"""Offline contracts for the research entry points and phasor illustration."""

from pathlib import Path
import re
import xml.etree.ElementTree as ET

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs" / "guide"
OVERRIDES = ROOT / "docs" / "overrides"


def test_research_links_and_experiment_context() -> None:
    page = (OVERRIDES / "home.html").read_text(encoding="utf-8")
    navigation = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    for name in ("research", "coverage", "reference", "calibrator", "matrix"):
        assert f'href="{name}/' in page
        assert f"{name}.md" in navigation and (GUIDE / f"{name}.md").is_file()
    assert 'href="research/#cite-the-paper"' in page
    research = (GUIDE / "research.md").read_text(encoding="utf-8")
    doi = "https://doi.org/10.1109/SGSMA65955.2026.11618772"
    assert f'href="{doi}"' in page
    assert f"[doi]: {doi}" in research
    for source in (page, research, (ROOT / "README.md").read_text(encoding="utf-8")):
        assert not re.search(r"paper-p03[^\s)\"]*\.pdf", source, re.I)
        assert "Read the manuscript (PDF)" not in source
    assert "16 estimators" in research and "34 simulated" in research
    assert "## Cite the paper" in research and "## Cite the software" in research


def test_researcher_routes_have_local_destinations_and_fallbacks() -> None:
    page = (OVERRIDES / "home.html").read_text(encoding="utf-8")
    journeys = page.split('class="journey-list"', 1)[1].split("</ol>", 1)[0]
    assert journeys.count("<li>") == 4
    for name in ("lab", "researcher", "panel", "coverage"):
        assert f'href="{name}/' in journeys
        assert (GUIDE / f"{name}.md").is_file()
    assert 'href="laboratory/"' in journeys
    assert 'href="laboratory/studies.html#studio"' in journeys
    assert "config.extra.web_lab == 'studio'" in journeys
    assert 'id="grid-frequency-benchmark"' in page
    assert "web_lab: phase" in (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert "## Generate the historical controls once" in (GUIDE / "panel.md").read_text(
        encoding="utf-8",
    )


def test_static_projection_matches_balanced_sixty_hz_phases() -> None:
    chart = ET.parse(OVERRIDES / "partials" / "phasors.html")
    waves = chart.findall(".//{*}path[@class='phase-wave']")
    assert len(waves) == 3
    for k, wave in enumerate(waves):
        points = np.asarray(
            re.findall(r"[ML]([0-9.]+) ([0-9.]+)", wave.attrib["d"]),
            dtype=float,
        )
        t = np.linspace(0, 0.020, 241)
        y = 192 - 129 * np.sin(2 * np.pi * 60 * t + np.deg2rad(37 - 120 * k))
        np.testing.assert_allclose(points[:, 0], 345 + 390 * t / 0.020, atol=0.0051)
        np.testing.assert_allclose(points[:, 1], y, atol=0.0051)
