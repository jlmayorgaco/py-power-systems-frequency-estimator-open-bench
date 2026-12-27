"""Checks of the off-grid acquisition study, protocol acquisition-282-v2."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from scripts import (
    acquisition282 as v1,
    acquisition282_report as v1_report,
    acquisition282_v2 as v2,
    acquisition282_v2_posthoc as posthoc,
)

P = v2.load_protocol()
# Unrelated to both splits, so no test touches a study population.
TEST_SEED = 9344
IDENTITY = [TEST_SEED, 1]
CLEAN = np.zeros(v1.N)


@pytest.mark.parametrize("severity", ["tone", "ramp", "composite"])
def test_on_grid_chain_is_bit_identical_to_v1(severity):
    old = v1_report.load_protocol()
    noise = v2.noise_of("clustered", 40.0, IDENTITY)
    shared = [k for k, c in P["conditions"].items() if c == old["conditions"].get(k)]
    assert len(shared) == 14
    for name in shared:
        args = (severity, 0.7, 50, noise)
        a = v1.acquire(*args, v1_report.condition(old, name), IDENTITY)
        b = v2.acquire(*args, v2.condition(P, name), 0.0, IDENTITY)
        np.testing.assert_array_equal(a.voltage, b.voltage)
    np.testing.assert_array_equal(
        v2.shifted_reference(severity, 50, 0.0),
        v1.reference(severity, 50),
    )


def test_shifted_event_against_scalar_formulas():
    delta, phase, f = 0.3e-4, 0.4, 60
    v = v2.shifted_waveform("composite", phase, f, v1.labels(), 0.3)
    ref = v2.shifted_reference("composite", f, 0.3)
    for k in (100, 3000, 3001, 5000):
        t = (k - 3000) / 10000
        u = max(t - delta, 0)
        angle = phase + 2 * math.pi * (f * t - u * u)
        expected = math.sin(angle)
        if t >= delta:
            expected = 0.75 * math.sin(angle + math.pi / 4)
            expected += 0.15 * math.exp(-u / 0.03)
        assert v[k] == pytest.approx(expected, abs=1e-10)
        assert ref[k] == pytest.approx(f - 2 * u, abs=1e-12)


def test_only_the_grid_position_lets_one_microsecond_change_the_side():
    changes = {}
    for position in P["event_positions"]:
        changes[position] = [
            v2.acquire(
                "composite",
                0.1,
                60,
                CLEAN,
                v2.condition(P, "jitter_1us"),
                v2.event_fraction(position, [TEST_SEED, b]),
                [TEST_SEED, b],
            ).side_changes
            for b in range(20)
        ]
    assert 0 < sum(changes["grid"]) < 20
    assert sum(changes["mid"]) == 0
    fractions = [v2.event_fraction("random", [7, b]) for b in range(200)]
    assert 0 <= min(fractions) < 0.1 < 0.9 < max(fractions) < 1


def test_bursts_have_the_registered_loss_and_length():
    runs, lost = [], []
    for b in range(150):
        missing = ~v2.burst_mask(0.01, 10, [TEST_SEED, b])
        lost.append(missing.mean())
        edge = np.diff(np.r_[0, missing.astype(int), 0])
        runs += list(np.flatnonzero(edge == -1) - np.flatnonzero(edge == 1))
    # About 1200 runs with geometric lengths, so both have a few percent of error.
    assert np.mean(lost) == pytest.approx(0.01, rel=0.2)
    assert np.mean(runs) == pytest.approx(10, rel=0.15)
    with pytest.raises(ValueError, match="burst"):
        v2.burst_mask(0.01, 0.5, IDENTITY)


def test_acquisition_streams_differ():
    draws = [np.random.default_rng([*IDENTITY, k]).random() for k in range(5)]
    assert len(set(draws)) == 5


@pytest.mark.parametrize(
    ("lo", "hi", "region", "expected"),
    [
        (0.1, 0.2, [0, 0.25], "SUPPORTED"),
        (0.2, 0.3, [0, 0.25], "INCONCLUSIVE"),
        (0.3, 0.4, [0, 0.25], "REFUTED"),
        (6, 9, [5, None], "SUPPORTED"),
        (1, 4, [5, None], "REFUTED"),
        (math.nan, math.nan, [5, None], "NOT EVALUABLE"),
    ],
)
def test_verdict(lo, hi, region, expected):
    assert v2.verdict(lo, hi, region) == expected


def test_summary_keeps_an_outlier_and_reports_the_median_and_maximum():
    scores = np.ones((4, 1, len(v2.SCORES)))
    scores[:, 0, v2.SCORES.index("change_rms")] = [1, 2, 3, 94]
    row = v2.summarize(pd.DataFrame({"cell": ["x"]}), scores, P).iloc[0]
    assert (row.change_rms, row.change_rms_median, row.change_rms_max) == (25, 2.5, 94)
    assert row.change_rms_max_block == 3
    assert row.change_rms_lo < 25 < row.change_rms_hi


def test_changed_protocol_is_rejected(tmp_path):
    copy = tmp_path / "p.json"
    text = v2.PROTOCOL.read_text(encoding="utf8").replace("[0, 0.25]", "[0, 0.30]")
    copy.write_text(text, encoding="utf8")
    with pytest.raises(ValueError, match="changed"):
        v2.load_protocol(copy)


def test_outlier_tests_attribute_a_constructed_and_reject_a_quiet_case(monkeypatch):
    # A single noisy pair on a falling crossing arms the detector and fires it.
    noise = np.zeros(v1.N)
    clean = v2.shifted_waveform("tone", v2.phase_draw(IDENTITY), 60, v1.labels(), 0.0)
    late = np.arange(1, v1.N)
    k = late[(late > 5000) & (clean[:-1] > 0) & (clean[1:] <= 0)][0] + 2
    noise[k], noise[k + 1] = -0.4, 0.4
    monkeypatch.setattr(v2, "noise_of", lambda *_: noise)
    args = ("tone", 60, "clustered", 40.0, 0.0, IDENTITY, 0.5)
    row = v2.outlier_tests(*args)
    assert row["extra_crossings"] == 1
    assert row["rmse_hz"] > 5
    assert row["verdict"] == "ATTRIBUTED"
    monkeypatch.setattr(v2, "noise_of", lambda *_: CLEAN)
    row = v2.outlier_tests(*args)
    assert (row["extra_crossings"], row["verdict"]) == (0, "UNKNOWN")


def test_post_hoc_analyses_are_reproduced():
    # The full table takes about a minute. The command line checks all of it.
    posthoc.check(rows=12)


def test_irregular_detections():
    expected, found = np.array([100, 200, 300]), np.array([99, 104, 201, 250])
    # Repeated near 100, alone at 250 and missing at 300.
    assert posthoc.irregular(expected, found, 20).tolist() == [100, 250, 300]


def test_recorded_confirmation_is_reproduced():
    # The command line also repeats every outlier and one whole block.
    v2.check_files(v2.EVIDENCE)
    v2.check_tables(v2.EVIDENCE, P)
    v2.check_applied(v2.EVIDENCE, P)
    v2.check_outliers(v2.EVIDENCE, P, rows=6)


@pytest.fixture
def tampered(tmp_path, monkeypatch):
    """Copy the evidence and refresh every hash after an edit."""
    for f in v2.EVIDENCE.iterdir():
        (tmp_path / f.name).write_bytes(f.read_bytes())

    def edit(name, change):
        frame = pd.read_csv(tmp_path / name)
        change(frame)
        v2.write_csv(frame, tmp_path / name, 10)
        path = tmp_path / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf8"))
        manifest[name] = v2.file_hash(tmp_path / name)
        path.write_text(json.dumps(manifest), encoding="utf8")
        monkeypatch.setattr(v2, "MANIFEST_SHA256", v2.file_hash(path))
        v2.check_files(tmp_path)
        return tmp_path

    return edit


@pytest.mark.parametrize("change", ["edit", "drop"])
def test_check_rejects_a_changed_summary_hash(tmp_path, change):
    for f in v2.EVIDENCE.iterdir():
        (tmp_path / f.name).write_bytes(f.read_bytes())
    path = tmp_path / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf8"))
    if change == "edit":
        manifest["summary.csv.gz"] = "0" * 64
    else:
        del manifest["summary.csv.gz"]
    path.write_text(json.dumps(manifest), encoding="utf8")
    with pytest.raises(ValueError, match="manifest"):
        v2.check(tmp_path, rerun=0)


@pytest.mark.parametrize("name", v2.COMMITTED)
def test_check_rejects_a_missing_or_edited_file(tmp_path, name):
    for f in v2.EVIDENCE.iterdir():
        (tmp_path / f.name).write_bytes(f.read_bytes())
    path = tmp_path / name
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="differs from the manifest"):
        v2.check(tmp_path, rerun=0)
    path.unlink()
    with pytest.raises(ValueError, match="missing"):
        v2.check(tmp_path, rerun=0)


def test_check_recomputes_an_outlier_verdict(tampered):
    def flip(frame):
        assert frame.verdict[0] == "UNKNOWN"
        frame.loc[0, "verdict"] = "ATTRIBUTED"

    with pytest.raises(ValueError, match="outliers is not reproduced"):
        v2.check_outliers(tampered("outliers.csv", flip), P, rows=1)


def test_check_notices_a_dropped_outlier_cell(tampered):
    def drop(frame):
        frame.drop(index=0, inplace=True)

    with pytest.raises(ValueError, match="omits"):
        v2.check_outliers(tampered("outliers.csv", drop), P, rows=0)


def test_check_recomputes_side_changes(tampered):
    def edit(frame):
        frame["side_changes_total"] = 99

    with pytest.raises(ValueError, match="applied is not reproduced"):
        v2.check_applied(tampered("applied.csv", edit), P)


def test_check_rebuilds_primary_from_the_block_values(tampered):
    def edit(frame):
        frame.loc[frame.condition == "burst_5ms_hold", "change_rms"] *= 2

    with pytest.raises(ValueError, match="primary change_rms"):
        v2.check_tables(tampered("primary.csv.gz", edit), P)


def test_fixed_bursts_keep_the_length_and_the_loss():
    runs, lost = set(), []
    for b in range(150):
        missing = ~posthoc.fixed_burst_mask(0.01, 10, [TEST_SEED, b])
        lost.append(missing.mean())
        edge = np.diff(np.r_[0, missing.astype(int), 0])
        starts, ends = np.flatnonzero(edge == 1), np.flatnonzero(edge == -1)
        runs |= {e - s for s, e in zip(starts, ends, strict=True) if s > 0 and e < v1.N}
    # Two bursts may touch, which gives a multiple of ten.
    assert {r % 10 for r in runs} == {0}
    assert np.mean(lost) == pytest.approx(0.01, rel=0.2)


def test_note_quotes_the_recorded_headline():
    note = (v2.DOCS / "ADQUISICION344.md").read_text(encoding="utf8")
    assert v2.headline_markdown(pd.read_csv(v2.EVIDENCE / "headline.csv")) in note
    comparison = pd.read_csv(v2.EVIDENCE / "grid_comparison.csv")
    assert v2.comparison_markdown(comparison) in note
    result = json.loads((v2.EVIDENCE / "result.json").read_text(encoding="utf8"))
    assert result["checks_passed"]
    assert result["withheld_cells"] == 0


def test_recorded_post_hoc_counts():
    folder = posthoc.EVIDENCE
    counts = json.loads((folder / "outlier_counts.json").read_text(encoding="utf8"))
    assert counts == posthoc.outlier_counts(pd.read_csv(folder / "outliers.csv"))
    hashes = json.loads((folder / "summary_hash.json").read_text(encoding="utf8"))
    manifest = json.loads((v2.EVIDENCE / "manifest.json").read_text(encoding="utf8"))
    assert hashes["summary.csv.gz"] == manifest["summary.csv.gz"]
    moved = pd.read_csv(folder / "moved_detections.csv")
    large = moved[moved.change_hz > 0.02]
    assert (len(moved), len(large)) == (360, 11)
    assert (large.side_changes == 0).sum() == 4
    # Leaving out the moved samples explains one record. Relocation explains six.
    assert (large.excluded_hz < 0.01).sum() == 1
    assert (large.relocated_hz < 0.01).sum() == 6
    assert (large.root_shift_us > 100).sum() == 4
