"""Verify cross-file identities and denominators without replaying the full panel."""

import json
from pathlib import Path

import pytest
from scripts.plot_prony275 import load

DATA = Path(__file__).resolve().parents[1] / "docs/next/evidencia/prony275"


def read(name):
    return json.loads((DATA / (name + ".json")).read_bytes())


def test_production_evidence_preserves_all_traces_and_failures():
    summary = read("summary")
    panel = read("panel")
    audit = read("recheck")
    assert summary == panel["grouped"]
    assert summary["result_sha256"] == summary["baseline_sha256"]
    assert (
        summary["records"]
        == summary["prony_identical"]
        == audit["identical_npz"]
        == 2700
    )
    assert summary["valid_prony_samples"] == audit["valid_samples"] == 20447400
    assert summary["max_error_hz"] == audit["maximum_hz"] == 0
    assert summary["historical_failures"] == 2
    assert audit["failures"] == [
        ["N03", 14, "esprit", "ValueError"],
        ["N03", 47, "esprit", "ValueError"],
    ]
    for name in ("inferred_historical", "inferred_grouped"):
        counts = panel[name]
        assert (
            counts["updates"] == 60 * (43 * 500 + 2 * 567) + 267 * counts["prefix_jobs"]
        )
    assert panel["avoided_updates"] == 267 * (1303 - 480)


def test_result_files_describe_one_verified_reference():
    paired = read("paired")
    solver = read("solver")
    pinned = read("summary")["baseline_sha256"]
    assert (
        pinned
        == paired["baseline_sha256"]
        == read("instrumentation")["baseline_sha256"]
    )
    assert pinned == solver["verified_inventory_sha256"]
    assert (
        paired["p03_revision"]
        == solver["baseline_revision"]
        == read("paired.poles")["revision"]
    )
    times, disagreements = load(DATA)
    assert times.shape == (2, 6)
    assert paired["verified_predictions"] == 36
    for i, pair in enumerate(paired["pairs"]):
        assert pair["ratio"] == pytest.approx(times[0, i] / times[1, i])
    assert disagreements.shape == (2, 3)
    assert (disagreements > 0).any()


def test_all_timed_variants_have_a_reference_comparison():
    solver = read("solver")
    assert set(solver["cases"]) == {"F34-00", "H01-00", "H02-00", "N03-14", "N03-47"}
    f34 = solver["cases"]["F34-00"]
    assert (f34["first_timed_end"], f34["last_timed_end"]) == (2689, 3319)
    assert len(f34["timings"]) == 3 * 2 * 2 * 2 * 6
    assert len(f34["summary_s"]) == 24
    assert all(s["n"] == 6 for s in f34["summary_s"].values())
    assert all("matches" in t["verified_209_equivalence"] for t in f34["timings"])
    assert len(solver["worker_trials"]) == 12
    for row in solver["worker_trials"]:
        assert len(row["verified_209_equivalence"]) == 2 * row["workers"]
        operation = "eigh" if row["factorization"] == "gram-eigh" else "svd"
        for diagnostic in row["cold_diagnostics"] + row["warm_diagnostics"]:
            assert diagnostic["solver_calls"][operation] == 767
            assert diagnostic["hankel_logical_write_bytes"] == 767 * 166 * 168 * 8


def test_recorded_windows_scipy_results_match_the_compiled_reference():
    rows = read("paired.poles")["cases"]
    assert len(rows) == 8
    for row in rows:
        backends = row["backends"]
        assert backends["scipy-svd"] == backends["p03"]
