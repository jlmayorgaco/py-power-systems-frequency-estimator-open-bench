"""Unit checks for the production profiling instrumentation."""

import types

import pytest
from scripts import profile232_production as profile


def test_timing_wrapper_preserves_result_and_counts(monkeypatch):
    module = types.SimpleNamespace(call=lambda x: x + 1)
    profile._stages.clear()
    profile.wrap(module, "call", lambda x: f"call_{x}")
    assert module.call(2) == 3
    assert module.call(2) == 3
    assert profile._stages["call_2"] >= 0
    assert "call_3" not in profile._stages


def test_failed_stage_is_timed():
    profile._stages.clear()
    with pytest.raises(ValueError), profile.timed("failed"):
        raise ValueError("test")
    assert profile._stages["failed"] >= 0


def test_execution_does_not_reuse_prior_stage_counts(monkeypatch):
    def run(job):
        with profile.timed("input"):
            return job[0]

    monkeypatch.setattr(profile.panel, "_run", run)
    profile._stages["stale"] = 10
    result = profile.execute(("record",))
    assert result["name"] == "record"
    assert set(result["stages"]) == {"input"}
    assert result["other_seconds"] >= 0
