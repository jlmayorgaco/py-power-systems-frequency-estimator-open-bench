"""Unit tests for TimingHarness."""

from __future__ import annotations

import gc
import tracemalloc

import numpy as np
import pytest

from openfreqbench.estimators.baseline_passthrough import BaselinePassthrough
from openfreqbench.profiling import timing
from openfreqbench.profiling.timing import (
    TimingHarness,
    cpu_now_ns,
    measure,
    measure_cm,
    now_ns,
    summarize_tte,
)


def test_timed_run_returns_tuple():
    est = BaselinePassthrough()  # default f_nom=60.0
    v = np.sin(2 * np.pi * 60.0 * np.arange(0, 0.1, 1e-4))
    f_hat, elapsed = TimingHarness().timed_run(est, v)
    assert isinstance(elapsed, float)
    assert elapsed >= 0.0
    assert len(f_hat) == len(v)


def test_clock_functions_fall_back_to_second_precision(monkeypatch):
    monkeypatch.setattr(timing.time, "perf_counter_ns", None)
    monkeypatch.setattr(timing.time, "perf_counter", lambda: 1.25)
    monkeypatch.setattr(timing.time, "process_time_ns", None)
    monkeypatch.setattr(timing.time, "process_time", lambda: 2.5)
    assert now_ns() == 1_250_000_000
    assert cpu_now_ns() == 2_500_000_000


def test_cpu_clock_reports_unavailability_without_wall_clock_substitution(monkeypatch):
    monkeypatch.setattr(timing.time, "process_time_ns", None)
    monkeypatch.setattr(timing.time, "process_time", None)
    monkeypatch.setattr(timing.time, "clock", None, raising=False)
    with pytest.raises(RuntimeError, match="CPU clock"):
        cpu_now_ns()


def test_measure_returns_block_result_and_wall_cpu_attributes():
    measured = measure(lambda value, scale=1: value * scale, 6, scale=7)
    assert measured.result == 42
    assert measured.t_wall_ns >= 0
    assert measured.t_cpu_ns >= 0


def test_measure_cm_populates_timings_after_one_block():
    with measure_cm() as measured:
        measured.result = sum(range(100))
    assert measured.result == 4950
    assert measured.t_wall_ns >= 0
    assert measured.t_cpu_ns >= 0


@pytest.mark.parametrize("initial_gc", [True, False])
@pytest.mark.parametrize("initial_tracing", [True, False])
def test_timed_run_preserves_preexisting_gc_and_tracemalloc_state(
    initial_gc,
    initial_tracing,
):
    if initial_gc:
        gc.enable()
    else:
        gc.disable()
    if initial_tracing:
        if not tracemalloc.is_tracing():
            tracemalloc.start()
    elif tracemalloc.is_tracing():
        tracemalloc.stop()
    try:
        estimator = BaselinePassthrough()
        wave = np.ones(100)
        TimingHarness().timed_run(estimator, wave)
        assert gc.isenabled() is initial_gc
        assert tracemalloc.is_tracing() is initial_tracing
    finally:
        gc.enable()
        if tracemalloc.is_tracing():
            tracemalloc.stop()


def test_timed_run_restores_global_state_when_estimator_raises():
    was_gc_enabled = gc.isenabled()
    was_tracing = tracemalloc.is_tracing()

    class FailingEstimator:
        def run(self, _values):
            raise RuntimeError("estimator failed")

    with pytest.raises(RuntimeError, match="estimator failed"):
        TimingHarness().timed_run(FailingEstimator(), np.ones(10))
    assert gc.isenabled() is was_gc_enabled
    assert tracemalloc.is_tracing() is was_tracing


def test_summarize_tte_reports_percentiles_in_milliseconds_and_histogram():
    result = summarize_tte([0, 1_000_000, 2_000_000], bins_ms=[0, 1, 2])
    assert result["count"] == 3
    assert result["mean_ms"] == pytest.approx(1.0)
    assert result["p50_ms"] == pytest.approx(1.0)
    assert result["p90_ms"] == pytest.approx(1.8)
    assert result["p95_ms"] == pytest.approx(1.9)
    assert result["p99_ms"] == pytest.approx(1.98)
    assert result["max_ms"] == pytest.approx(2.0)
    assert result["histogram_ms"] == {"edges_ms": [0.0, 1.0, 2.0], "counts": [1, 2]}


def test_summarize_tte_empty_input_has_null_statistics():
    result = summarize_tte([])
    assert result == {
        "count": 0,
        "mean_ms": None,
        "p50_ms": None,
        "p90_ms": None,
        "p95_ms": None,
        "p99_ms": None,
        "max_ms": None,
        "histogram_ms": None,
    }


@pytest.mark.parametrize(
    "values",
    [[-1], [float("nan")], [float("inf")], [None], [True]],
)
def test_summarize_tte_rejects_invalid_data(values):
    with pytest.raises(ValueError, match="finite nonnegative"):
        summarize_tte(values)


def test_summarize_tte_rejects_invalid_histogram_edges():
    with pytest.raises(ValueError, match="strictly increasing"):
        summarize_tte([1000], bins_ms=[0, 1, 1])
