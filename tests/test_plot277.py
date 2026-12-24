"""Focused checks for deterministic, gap-preserving SVG trace output."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np

from openfreqbench.reports.candidate_plot import render_trace


def test_invalid_candidate_and_empty_traces_are_valid_svg() -> None:
    svg = render_trace(
        "A <candidate> & test",
        np.array([]),
        np.array([]),
        np.array([[]]),
        None,
    )
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert root.find("{http://www.w3.org/2000/svg}title").text == "A <candidate> & test"
    assert "Estimate availability" in svg
    assert "Event detail" not in svg


def test_missing_estimates_are_not_bridged() -> None:
    candidate = np.array([50.0, 50.1, np.nan, 50.4, 50.5])
    svg = render_trace(
        "gap",
        np.ones(5),
        np.full(5, 50.0),
        np.array([candidate, np.full(5, 50.0)]),
        2,
    )
    root = ET.fromstring(svg)
    ns = {"s": "http://www.w3.org/2000/svg"}
    candidate_paths = [
        p.attrib["d"]
        for p in root.findall(".//s:path", ns)
        if p.attrib.get("stroke") == "#006d80"
    ]
    assert candidate_paths
    assert all("M" in path and "L" in path for path in candidate_paths)
    assert all(path.count("M") >= 2 for path in candidate_paths)


def test_dense_trace_is_bounded_and_preserves_spike() -> None:
    n = 200_000
    candidate = np.full(n, 50.0)
    candidate[123_456] = 55.0
    svg = render_trace(
        "dense",
        np.ones(n),
        np.full(n, 50.0),
        np.array([candidate]),
        123_456,
    )
    assert len(svg) < 150_000
    root = ET.fromstring(svg)
    ns = {"s": "http://www.w3.org/2000/svg"}
    candidate_paths = [
        p.attrib["d"]
        for p in root.findall(".//s:path", ns)
        if p.attrib.get("stroke") == "#006d80"
    ]
    assert candidate_paths
    # The overview preserves the one-sample maximum as a visible upper point.
    assert any(
        any(float(pair.split(",")[1]) < 140 for pair in path.split()[1:])
        for path in candidate_paths
    )


def test_common_support_rejects_disjoint_finite_samples() -> None:
    candidate = np.full(100, 50.0)
    reference = np.full(100, 50.0)
    baseline_a = np.array([50.0, np.nan] * 50)
    baseline_b = np.array([np.nan, 50.0] * 50)
    svg = render_trace(
        "disjoint",
        np.ones(100),
        reference,
        np.array([candidate, baseline_a, baseline_b]),
        30,
    )
    root = ET.fromstring(svg)
    ns = {"s": "http://www.w3.org/2000/svg"}
    rows = root.findall(".//s:rect", ns)
    # Candidate coverage is complete, but the baseline intersection is empty.
    assert any(r.attrib.get("y") == "761.0" for r in rows)
    assert not any(r.attrib.get("y") == "771.0" for r in rows)
