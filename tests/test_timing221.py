"""Negative controls for the prospective timing experiment."""

import copy
import json
from pathlib import Path

import pytest
from scripts import timing221 as timing, verify_timing221 as strict


def test_signal_is_paired_and_reproducible():
    a, truth = timing.signal(1000)
    assert timing.signal(1000) == (a, truth)
    assert timing.signal(1001)[0] != a
    assert len(a) == len(truth) == timing.CONFIG["samples"]


def test_delay_and_held_controls():
    values, _ = timing.signal(1000)
    normal, _, _ = timing.stream(values, "crossing")
    delayed, _, _ = timing.stream(values, "delayed")
    held, _, _ = timing.stream(values, "held")
    assert len(held) == 1
    assert held[0] == normal[0]
    assert delayed[0][:2] == normal[0][:2]
    assert delayed[0][2] - normal[0][2] == timing.CONFIG["delay_samples"]
    assert all(physical <= emission for physical, _, emission in normal)


def test_retrospective_shift_is_rejected():
    with pytest.raises(ValueError, match="timestamp"):
        timing.grid([(100, 60, 50)])


def test_lock_drift_and_digest(monkeypatch):
    lock = timing.make_lock()
    digest = timing.sha(timing.encode(lock))
    timing.validate_lock(lock, digest)
    altered = copy.deepcopy(lock)
    altered["config"]["delay_samples"] = 99
    with pytest.raises(ValueError):
        timing.validate_lock(altered, digest)
    monkeypatch.setattr(timing, "source_hash", lambda: "0" * 64)
    with pytest.raises(ValueError):
        timing.validate_lock(lock, digest)


def test_repeated_inputs_rejected():
    exploratory = {"count": 1, "evidence": [{"seed": 1, "signal_sha256": "same"}]}
    confirmatory = {"count": 1, "evidence": [{"seed": 2, "signal_sha256": "same"}]}
    with pytest.raises(ValueError, match="Repeated"):
        timing.check_split(exploratory, confirmatory)


def test_evidence_replay_and_failure_detection():
    result = json.loads(timing.encode(timing.run(1000, 2)))
    timing.verify_evidence(result)
    corrupted = copy.deepcopy(result)
    corrupted["evidence"][0]["methods"]["crossing"]["records"][0][0] += 1
    with pytest.raises(ValueError, match="timing mismatch"):
        timing.verify_evidence(corrupted)
    missing = copy.deepcopy(result)
    del missing["evidence"][0]["methods"]["crossing"]
    with pytest.raises(ValueError, match="Unreported"):
        timing.verify_evidence(missing)


def test_budget_withholding():
    result = timing.run(1000, 2)
    held = [r for r in result["comparisons"] if r["b"] == "held"]
    delayed = [r for r in result["comparisons"] if r["b"] == "delayed"]
    assert all(r["status"] == "unsupported" for r in held)
    assert delayed[0]["status"] == "unsupported"
    assert delayed[-1]["status"] == "ok"


@pytest.fixture
def registered_run(tmp_path):
    lock = timing.make_lock()
    lock_path = tmp_path / "lock.json"
    lock_path.write_bytes(timing.encode(lock))
    exploration = timing.run(strict.EXPLORATORY_SEED, strict.EXPLORATORY_COUNT)
    exploration_path = tmp_path / "exploratory.json"
    exploration_path.write_bytes(timing.encode(exploration))
    confirmatory = timing.run(strict.CONFIRMATORY_SEED, strict.CONFIRMATORY_COUNT)
    confirmatory["lock_sha256"] = strict.LOCK_SHA256
    confirmatory["exploratory_sha256"] = timing.sha(exploration_path.read_bytes())
    confirmatory_path = tmp_path / "confirmatory.json"
    confirmatory_path.write_bytes(timing.encode(confirmatory))
    return confirmatory, confirmatory_path, lock_path, exploration_path


def test_strict_verifier_links_frozen_registration_and_exploration(registered_run):
    _, confirmatory, lock, exploratory = registered_run
    result = strict.verify_registered(confirmatory, lock, exploratory)
    assert result["status"] == "verified"
    assert result["registration_sha256"] == strict.LOCK_SHA256
    assert result["confirmatory_seed"] == strict.CONFIRMATORY_SEED
    assert result["confirmatory_count"] == strict.CONFIRMATORY_COUNT


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("lock_sha256", "wrong", "frozen registration"),
        ("exploratory_sha256", "wrong", "this exploration"),
    ],
)
def test_strict_verifier_rejects_altered_registration_links(
    registered_run,
    tmp_path,
    field,
    value,
    message,
):
    confirmatory, _, lock, exploratory = registered_run
    altered = copy.deepcopy(confirmatory)
    altered[field] = value
    changed_path = tmp_path / f"altered-{field}.json"
    changed_path.write_bytes(timing.encode(altered))

    with pytest.raises(ValueError, match=message):
        strict.verify_registered(changed_path, lock, exploratory)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("seed", strict.CONFIRMATORY_SEED + 1, "Unexpected confirmatory split"),
        ("count", strict.CONFIRMATORY_COUNT - 1, "Unexpected confirmatory split"),
    ],
)
def test_strict_verifier_rejects_reduced_or_incorrect_confirmatory_split(
    registered_run,
    tmp_path,
    field,
    value,
    message,
):
    confirmatory, _, lock, exploratory = registered_run
    altered = copy.deepcopy(confirmatory)
    altered[field] = value
    if field == "count":
        altered["evidence"].pop()
    changed_path = tmp_path / f"altered-{field}.json"
    changed_path.write_bytes(timing.encode(altered))

    with pytest.raises(ValueError, match=message):
        strict.verify_registered(changed_path, lock, exploratory)


@pytest.mark.parametrize(
    ("field", "value"),
    [("seed", strict.EXPLORATORY_SEED + 1), ("count", strict.EXPLORATORY_COUNT - 1)],
)
def test_strict_verifier_rejects_reduced_or_incorrect_exploratory_split(
    registered_run,
    tmp_path,
    field,
    value,
):
    _, confirmatory, lock, exploratory = registered_run
    altered = json.loads(exploratory.read_text(encoding="utf-8"))
    altered[field] = value
    if field == "count":
        altered["evidence"].pop()
    changed_path = tmp_path / f"altered-exploratory-{field}.json"
    changed_path.write_bytes(timing.encode(altered))

    with pytest.raises(ValueError, match="Unexpected exploratory split"):
        strict.verify_registered(confirmatory, lock, changed_path)


def test_strict_verifier_rejects_changed_frozen_lock(registered_run, tmp_path):
    _, confirmatory, _, exploratory = registered_run
    altered_lock = tmp_path / "altered-lock.json"
    altered_lock.write_bytes(timing.encode({"config": {}, "status": "prospective"}))

    with pytest.raises(ValueError, match="registration digest"):
        strict.verify_registered(confirmatory, altered_lock, exploratory)


@pytest.mark.parametrize("field", ["init_ns", "wall_ns"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, 1.5])
def test_strict_verifier_rejects_nonsensical_durations(
    registered_run,
    tmp_path,
    field,
    value,
):
    confirmatory, _, lock, exploratory = registered_run
    altered = copy.deepcopy(confirmatory)
    altered["evidence"][0]["methods"]["crossing"][field] = value
    changed_path = tmp_path / f"bad-{field}-{value!s}.json"
    changed_path.write_text(json.dumps(altered, allow_nan=True), encoding="utf-8")

    with pytest.raises(ValueError, match=f"invalid {field}"):
        strict.verify_registered(changed_path, lock, exploratory)


def test_strict_verifier_rejects_unregistered_method(registered_run, tmp_path):
    confirmatory, _, lock, exploratory = registered_run
    altered = copy.deepcopy(confirmatory)
    altered["evidence"][0]["methods"]["intruder"] = {
        "init_ns": 0,
        "wall_ns": 0,
    }
    changed_path = tmp_path / "unknown-method.json"
    changed_path.write_bytes(timing.encode(altered))

    with pytest.raises(ValueError, match="unknown method"):
        strict.verify_registered(changed_path, lock, exploratory)


def test_strict_verifier_requires_environment(registered_run, tmp_path):
    confirmatory, _, lock, exploratory = registered_run
    altered = copy.deepcopy(confirmatory)
    altered.pop("environment")
    changed_path = tmp_path / "missing-environment.json"
    changed_path.write_bytes(timing.encode(altered))

    with pytest.raises(ValueError, match="environment"):
        strict.verify_registered(changed_path, lock, exploratory)


def test_committed_protocol_keeps_the_registered_lock_identity():
    lock_path = (
        Path(__file__).resolve().parents[1] / "docs/next/protocols/timing221.json"
    )
    assert timing.sha(lock_path.read_bytes()) == strict.LOCK_SHA256
    timing.validate_lock(
        json.loads(lock_path.read_text(encoding="utf-8")),
        strict.LOCK_SHA256,
    )
