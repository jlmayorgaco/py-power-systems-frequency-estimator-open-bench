"""Acceptance and failure checks for the frozen UKF controls."""

import json

import pytest
from scripts.controls212 import EVIDENCE, reproduce, validate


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


def test_replay_matches_recorded_controls():
    recorded = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    replay = reproduce()
    for document in (recorded, replay):
        for row in document["controls"]:
            row.pop("python")
            row.pop("numpy")
    assert replay == recorded
