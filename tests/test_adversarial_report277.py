"""Exercise the contributor CLI with failed trials and independently changed evidence."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path
import shutil

import pytest
from typer.testing import CliRunner

from openfreqbench.application.research_types import CASES, METHODS
from openfreqbench.cli.app import app
from openfreqbench.runners.research import benchmark


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _reseal_edit(path: Path, manifest: Path) -> None:
    """Change one file and its recorded hash, preserving the exact JSON formatting."""
    original = path.read_bytes()
    changed = (
        original + b"\n<!-- revised -->\n"
        if path.suffix == ".svg"
        else original.replace(b"execution error", b"no valid estimates")
    )
    assert changed != original
    path.write_bytes(changed)
    old = hashlib.sha256(original).hexdigest().encode()
    new = hashlib.sha256(changed).hexdigest().encode()
    assert old in manifest.read_bytes()
    manifest.write_bytes(manifest.read_bytes().replace(old, new))


def _run(
    source: Path,
    digest: str,
    dest: Path,
    *options: str,
    expected: int = 0,
) -> None:
    result = CliRunner().invoke(
        app,
        [
            "candidate-report",
            str(source),
            "--expected-sha256",
            digest,
            "-o",
            str(dest),
            *options,
        ],
        catch_exceptions=False,
    )
    assert result.exit_code == expected, result.output


@pytest.fixture(scope="module")
def failed_study(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, Path]:
    root = tmp_path_factory.mktemp("failed-research")
    method = root / "method.py"
    method.write_text(
        "def estimate(t, v): raise RuntimeError('unavailable')\n",
        encoding="utf-8",
    )
    source, dest = root / "results", root / "paper"
    digest, _, failures = benchmark(method, source, seed=41073, trials=1)
    assert failures == len(CASES)
    method.unlink()
    _run(source, digest, dest)
    return source, digest, dest


def test_failed_trials_keep_the_planned_grid_without_inventing_examples(failed_study):
    source, digest, dest = failed_study
    _run(source, digest, dest, "--check")
    windows = _rows(dest / "windows.csv")
    assert len(windows) == 7 * len(METHODS)
    assert {
        (r["scenario"], r["window"], r["method"], r["seed"], r["expected"])
        for r in windows
    } == {
        (r["scenario"], r["window"], r["method"], r["seed"], r["expected"])
        for r in _rows(source / "scores.csv")
    }
    for row in windows:
        assert row["common"] == "0" and row["rmse_mhz"] == ""
        if row["method"] == "Candidate":
            assert row["valid"] == "0" and row["reason"] == "execution error"
            assert row["acquisition_ms"] == row["recovery_ms"] == ""
        else:
            assert int(row["valid"]) > 0

    summary = _rows(dest / "summary.csv")
    assert len(summary) == len(windows)
    for row in summary:
        assert row["planned"] == row["omitted"] == "1" and row["eligible"] == "0"
        assert row["mean_rmse_mhz"] == row["candidate_minus_control_mhz"] == ""
        assert row["lo95_mhz"] == row["hi95_mhz"] == ""

    selected = _rows(dest / "selection.csv")
    assert len(selected) == 3 * len(CASES)
    assert {(r["scenario"], r["role"]) for r in selected} == {
        (case, role) for case in CASES for role in ("first", "typical", "worst")
    }
    for row in selected:
        if row["role"] == "first":
            assert row["seed"] == "41073" and row["block"] == "0"
            assert (dest / row["figure"]).is_file()
        else:
            assert row["block"] == row["seed"] == row["figure"] == ""
            assert row["reason"] == "no_eligible_trial"


@pytest.mark.parametrize("change", ["windows.csv", "svg", "extra", "missing"])
def test_check_rebuilds_the_entire_export_and_leaves_changes_intact(
    failed_study,
    tmp_path,
    change,
):
    source, digest, original = failed_study
    dest = shutil.copytree(original, tmp_path / "paper")
    if change == "extra":
        (dest / "figures" / "other.svg").write_bytes(b"<svg/>")
    elif change == "missing":
        (dest / "table.tex").unlink()
    else:
        path = (
            next((dest / "figures").glob("*.svg")) if change == "svg" else dest / change
        )
        _reseal_edit(path, dest / "report.json")

    def snapshot():
        return {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()}

    before = snapshot()
    _run(source, digest, dest, "--check", expected=2)
    assert snapshot() == before


def test_changed_trace_invalidates_export_and_recheck(failed_study, tmp_path):
    original, digest, report = failed_study
    source = shutil.copytree(original, tmp_path / "changed")
    trace = next((source / "traces").glob("*.npz"))
    with trace.open("ab") as stream:
        stream.write(b"changed")
    dest = tmp_path / "new"
    _run(source, digest, dest, expected=2)
    assert not dest.exists()
    _run(source, digest, report, "--check", expected=2)


def test_rejects_resealed_source_scores_despite_matching_digest(failed_study, tmp_path):
    original, _, _ = failed_study
    source = shutil.copytree(original, tmp_path / "changed")
    manifest = source / "manifest.json"
    _reseal_edit(source / "scores.csv", manifest)
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    (source / "manifest.sha256").write_bytes((digest + "\n").encode())
    dest = tmp_path / "paper"
    _run(source, digest, dest, expected=2)
    assert not dest.exists()


def test_export_requires_a_new_destination_outside_the_evidence(failed_study, tmp_path):
    source, digest, _ = failed_study
    copy = shutil.copytree(source, tmp_path / "copy")
    nested = copy / "paper"
    _run(copy, digest, nested, expected=2)
    assert not nested.exists()
    dest = tmp_path / "paper"
    _run(source, digest, dest, "--check", expected=2)
    assert not dest.exists()
    dest.mkdir()
    _run(source, digest, dest, expected=2)
    assert list(dest.iterdir()) == []


def test_research_rejects_wrong_identity_and_campaign_options(failed_study, tmp_path):
    source, digest, _ = failed_study
    dest = tmp_path / "new"
    _run(source, "0" * 64, dest, expected=2)
    _run(source, digest, dest, "--campaign-sha256", digest, expected=2)
    _run(source, digest, dest, "--campaign", str(source), expected=2)
    assert not dest.exists()
