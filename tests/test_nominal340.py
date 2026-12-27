"""Evidence scripts of #340: identity with main, inventory and study."""

from __future__ import annotations

import csv
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest
from scripts import inventory340, nominal340, nominal340_posthoc

from openfreqbench.estimators.registry import EstimatorRegistry


def stored_revision() -> bool:
    if shutil.which("git") is None:
        return False
    found = subprocess.run(
        ["git", "cat-file", "-e", f"{inventory340.BASELINE}^{{commit}}"],
        cwd=inventory340.ROOT,
        capture_output=True,
    )
    return found.returncode == 0


@pytest.mark.skipif(not stored_revision(), reason="needs the Git history")
def test_every_registered_default_matches_the_revision_before_the_option() -> None:
    """All 40 defaults and 16 policies, bit for bit, on this machine.

    A later change that alters a default on purpose must move BASELINE.
    """
    assert inventory340.differences() == []


def test_the_inventory_covers_the_registry() -> None:
    with inventory340.OUTPUT.open(encoding="utf8", newline="") as source:
        rows = {row["method"]: row for row in csv.DictReader(source)}
    assert list(rows) == EstimatorRegistry.list_names()
    without = {name for name, row in rows.items() if "#341" in row["role"]}
    assert without == {"LKF"}
    assert {row["nominal_hz_after"] for row in rows.values()} & {"rejected"} == set()
    for name in rows.keys() - without:
        assert rows[name]["nominal_hz_after"] != "ignored", name


@pytest.mark.parametrize("name", EstimatorRegistry.list_names())
def test_the_inventory_is_not_stale(name: str) -> None:
    """Runs without Git, so CI fails if an estimator starts or stops reading the key.

    Describe the method in NOTES, then run python -m scripts.inventory340 --build.
    """
    with inventory340.OUTPUT.open(encoding="utf8", newline="") as source:
        rows = {row["method"]: row for row in csv.DictReader(source)}
    expected = inventory340.current(name)
    assert {key: rows[name][key] for key in expected} == expected


def test_a_filler_equal_to_the_nominal_can_be_valid() -> None:
    table = nominal340_posthoc.filler()
    given = table[table.nominal_hz == 50].groupby("method").valid_at_nominal.max()
    assert (given[["FFTPeak", "IpDFT", "Goertzel", "TKEO_DESA2"]] > 0).all()


def cell(change: list[float], **extra: object) -> pd.DataFrame:
    table = pd.DataFrame({"rmse_omitted": 1.0, "rmse_given": 1.0 + np.array(change)})
    return table.assign(identical=False, **extra)


def test_labels_follow_the_protocol() -> None:
    assert nominal340.label(cell([-0.1] * 15 + [0.2] * 5)) == "helps"
    assert nominal340.label(cell([0.1] * 15 + [-0.2] * 5)) == "hurts"
    assert nominal340.label(cell([0.1] * 14 + [-0.2] * 6)) == "undecided"
    assert nominal340.label(cell([1e-9] * 20)) == "undecided"
    assert nominal340.label(cell([-0.1] * 19 + [np.nan])) == "withheld"
    assert nominal340.label(cell([0.0] * 20).assign(identical=True)) == "identical"


def test_records_are_shared_and_off_nominal() -> None:
    p = nominal340.protocol()
    assert len(nominal340.methods()) == 32
    for condition in p["input"]["conditions"]:
        v, truth = nominal340.record(p, condition, 0, 340100)
        again, _ = nominal340.record(p, condition, 0, 340100)
        assert v.shape == truth.shape == (10_000,)
        assert v.tobytes() == again.tobytes()
        assert abs(truth[0] - round(truth[0] / 10) * 10) > 1e-6


def test_scores_use_the_samples_of_both_arms() -> None:
    p = nominal340.protocol()
    truth = np.full(10_000, 50.5)
    late, early = np.arange(10_000) >= 400, np.arange(10_000) >= 300
    rows = nominal340.score(
        p,
        truth,
        (np.where(late, 51.5, 99.0), early),
        (np.full(10_000, 50.0), late),
    )
    start = rows[0]
    assert start["rmse_omitted"] == pytest.approx(1.0)
    assert start["rmse_given"] == pytest.approx(0.5)
    assert start["coverage_omitted"] == pytest.approx(0.85)
    assert start["coverage_given"] == pytest.approx(0.8)
    assert (start["echo_omitted"], start["echo_given"]) == (0.0, 1.0)
