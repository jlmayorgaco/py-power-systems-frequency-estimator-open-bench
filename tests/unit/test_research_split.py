"""Fast contract tests for prospective split locks and audits."""

import csv
import hashlib
import json
from pathlib import Path

import pytest
from scripts import research_split as split

from openfreqbench.application.research import plan_experiment, schedule


def make_folder(path: Path, plan: dict, *, overlap: str | None = None) -> Path:
    path.mkdir()
    (path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    with (path / "scores.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("scenario", "seed", "signal_sha256"))
        for index, (scenario, seed) in enumerate(schedule(plan)):
            identity = hashlib.sha256(f"{scenario}:{seed}".encode()).hexdigest()
            if index == 0 and overlap is not None:
                identity = overlap
            for _ in range(3):
                writer.writerow((scenario, seed, identity))
    return path


@pytest.fixture
def experiment(tmp_path, monkeypatch):
    source = plan_experiment("streaming", "a" * 64, 10, 2)
    target = plan_experiment("offline", "b" * 64, 100, 60)
    exploratory = make_folder(tmp_path / "exploratory", source)
    confirmation = make_folder(tmp_path / "confirmation", target)
    summary = [{"status": "ok", "eligible": 60, "planned": 60}]

    def verify(folder):
        return ("c" if folder == exploratory else "d") * 64, summary

    monkeypatch.setattr(split, "verify_benchmark", verify)
    lock = tmp_path / "lock.json"
    digest = split.lock_plan(exploratory, "b" * 64, "offline", 100, 60, lock)
    return exploratory, confirmation, lock, digest, summary


def test_valid_split_and_no_overwrite(experiment):
    exploratory, confirmation, lock, digest, _ = experiment
    result = split.audit_lock(lock, digest, exploratory, confirmation)
    assert result["confirmatory_method_sha256"] == "b" * 64
    with pytest.raises(ValueError, match="outside"):
        split.lock_plan(
            exploratory,
            "b" * 64,
            "offline",
            100,
            60,
            exploratory / "mutation.json",
        )
    with pytest.raises(FileExistsError):
        split.lock_plan(exploratory, "b" * 64, "offline", 100, 60, lock)


def test_retained_digest_and_plan_drift(experiment):
    exploratory, confirmation, lock, digest, _ = experiment
    with pytest.raises(ValueError, match="SHA-256"):
        split.audit_lock(lock, "0" * 64, exploratory, confirmation)
    path = confirmation / "plan.json"
    plan = json.loads(path.read_text())
    plan["mode"] = "streaming"
    path.write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="locked plan"):
        split.audit_lock(lock, digest, exploratory, confirmation)


def test_input_overlap_and_incomplete_confirmation(experiment):
    exploratory, confirmation, lock, digest, summary = experiment
    source = json.loads((exploratory / "plan.json").read_text())
    identity = next(iter(split.input_ids(exploratory, source)))
    path = confirmation / "scores.csv"
    rows = list(csv.reader(path.open(encoding="utf-8", newline="")))
    for row in rows[1:4]:
        row[2] = identity
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    with pytest.raises(ValueError, match="inputs overlap"):
        split.audit_lock(lock, digest, exploratory, confirmation)
    for row in rows[1:4]:
        row[2] = "f" * 64
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    summary.append(
        {
            "status": "withheld",
            "scenario": "G3_E13_Impulsive_Outliers",
            "eligible": 0,
            "planned": 60,
            "reason": "insufficient_three_way_support",
        },
    )
    result = split.audit_lock(lock, digest, exploratory, confirmation)
    assert result["split_verified"] and not result["comparisons_complete"]
    assert result["withheld"] == summary[-1:]
    assert result["available"] == 1 and result["total"] == 2


def test_seed_and_trial_requirements():
    source = plan_experiment("streaming", "a" * 64, 10, 2)
    with pytest.raises(ValueError, match="overlap"):
        split.check_split(source, plan_experiment("offline", "b" * 64, 11, 60))
    with pytest.raises(ValueError, match="60"):
        split.check_split(source, plan_experiment("offline", "b" * 64, 100, 59))
    target = plan_experiment("offline", "b" * 64, 100, 60)
    target["coverage_min"] = 0.5
    with pytest.raises(ValueError, match="protocol"):
        split.check_split(source, target)
