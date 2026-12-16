"""Phase profile repetitions retain outcomes and remain separate from science runs."""

import gc
import hashlib
import tracemalloc

import pytest

from openfreqbench.profiling.phases import profile_repetitions, run_scientific_once


def _profile(repetitions, process):
    trace = [1, 2, 3]
    return profile_repetitions(
        lambda selected, config: (selected, dict(config)),
        lambda state, selected, config: process(state, selected, config),
        lambda _state: None,
        trace=trace,
        trace_sha256=hashlib.sha256(b"trace").hexdigest(),
        configuration={"filter": 5},
        repetitions=repetitions,
        recipe_id="profile-small-fixture",
    )


def test_three_repetitions_record_three_phases_and_reproducible_counts():
    report = _profile(3, lambda _state, _trace, _config: "ok")
    assert len(report.records) == 9
    assert [summary.phase for summary in report.summary] == [
        "initialization",
        "processing",
        "close",
    ]
    assert all(summary.planned == summary.completed == 3 for summary in report.summary)
    assert all(summary.failed == summary.skipped == 0 for summary in report.summary)
    assert all(
        record.cpu_seconds is not None and record.cpu_seconds >= 0
        for record in report.records
    )
    repeated = _profile(3, lambda _state, _trace, _config: "ok")
    assert [
        (
            summary.phase,
            summary.planned,
            summary.completed,
            summary.failed,
            summary.skipped,
        )
        for summary in report.summary
    ] == [
        (
            summary.phase,
            summary.planned,
            summary.completed,
            summary.failed,
            summary.skipped,
        )
        for summary in repeated.summary
    ]
    assert report.environment["cpu_clock"] == "time.process_time_ns"
    assert all(
        "hostname" not in key.lower() and "path" not in key.lower()
        for key in report.environment
    )


def test_failed_repetition_is_retained_and_excluded_from_timing_summary():
    calls = 0

    def process(_state, _trace, _config):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("measurement failed")
        return None

    report = _profile(3, process)
    records = [record for record in report.records if record.phase == "processing"]
    assert len(records) == 3
    assert records[1].status == "error"
    assert records[1].error_type == "RuntimeError"
    assert records[1].diagnostic == "measurement failed"
    summary = report.summary[1]
    assert (summary.planned, summary.completed, summary.failed) == (3, 2, 1)
    assert summary.cpu_median_seconds is not None


def test_repetitions_must_be_positive():
    with pytest.raises(ValueError, match="positive integer"):
        _profile(0, lambda *_: None)


def test_scientific_pass_runs_once_and_has_no_unrequested_cost():
    calls = 0

    def process():
        nonlocal calls
        calls += 1
        return "prediction"

    result = run_scientific_once(process)
    assert result.result == "prediction"
    assert result.cost_seconds is None
    assert calls == 1


def test_existing_gc_and_tracemalloc_states_are_preserved():
    was_enabled = gc.isenabled()
    if not tracemalloc.is_tracing():
        tracemalloc.start()
    try:
        _profile(1, lambda *_: None)
        assert tracemalloc.is_tracing()
        assert gc.isenabled() == was_enabled
        record = next(
            record
            for record in _profile(1, lambda *_: None).records
            if record.phase == "processing"
        )
        assert record.peak_tracemalloc_bytes is None
        assert "pre-existing" in record.memory_method
    finally:
        tracemalloc.stop()
