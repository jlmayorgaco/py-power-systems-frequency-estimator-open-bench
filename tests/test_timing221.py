"""Negative controls for the prospective timing experiment."""

import copy
import json

import pytest
from scripts import timing221 as timing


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
