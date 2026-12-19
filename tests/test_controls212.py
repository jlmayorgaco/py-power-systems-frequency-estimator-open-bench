"""Acceptance and failure checks for the frozen UKF controls."""

from copy import deepcopy
import json
import shutil
import subprocess

import pytest
from scripts.controls212 import (
    EVIDENCE,
    REVISIONS,
    ROOT,
    reproduce,
    validate,
    verify_stored,
)


@pytest.fixture
def rows():
    return json.loads(EVIDENCE.read_text(encoding="utf-8"))["controls"]


def test_recorded_controls(rows):
    validate(rows)
    assert all(len(row["package_python_sha256"]) > 0 for row in rows)
    assert rows[0]["source_sha256"] != rows[1]["source_sha256"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("revision", "0" * 40),
        ("rmse_hz", float("nan")),
        ("rmse_hz", 0.600857),
        ("first_valid", 334),
        ("valid_count", 19666),
        ("mask_sha256", "changed"),
        ("signal_sha256", "changed"),
    ],
)
def test_reject_corrupted_control(rows, field, value):
    rows[0][field] = value
    with pytest.raises(ValueError):
        validate(rows)


def test_reject_missing_or_reordered_controls(rows):
    for bad in (rows[:1], list(reversed(rows))):
        with pytest.raises(ValueError):
            validate(bad)


def test_changed_source_and_config_are_rejected():
    recorded = json.loads(EVIDENCE.read_bytes())
    for key in ("package_python_sha256", "source_sha256", "expected_rmse_hz"):
        changed = deepcopy(recorded)
        changed["controls"][0][key] = None
        with pytest.raises(ValueError):
            verify_stored(recorded, changed)
    changed = deepcopy(recorded)
    changed["config"]["q_omega"] = 8.0
    with pytest.raises(ValueError):
        verify_stored(recorded, changed)


def test_replay_matches_recorded_controls():
    if not shutil.which("git") or not (ROOT / ".git").exists():
        pytest.skip("The full-history measurements job replays the archived sources")
    for rev, _ in REVISIONS:
        if subprocess.run(
            ["git", "cat-file", "-e", rev],
            cwd=ROOT,
            check=False,
        ).returncode:
            pytest.skip("Requires both historical commits")
    verify_stored(json.loads(EVIDENCE.read_bytes()), reproduce())
