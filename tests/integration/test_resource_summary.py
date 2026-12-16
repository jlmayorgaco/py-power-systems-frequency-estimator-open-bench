"""End-to-end wiring from dual clock measurements to resource fairness."""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.application.clock_simulation import (
    ClockSimulationConfig,
    simulate_dual_clock,
)
from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.metrics.resource_summary import (
    ResourceRun,
    capture_resource_run,
    evaluate_resource_runs,
    summarize_resource_runs,
)
from openfreqbench.scenarios.suite import Budgets


def _clock_result(*, delivery: bool = True):
    frames = [
        PMU_Input(0.0, (1.0,), 0.0 if delivery else None),
        PMU_Input(0.01, (2.0,), 0.01 if delivery else None),
    ]
    return simulate_dual_clock(
        frames,
        lambda frame: None,
        [1_000, 2_000],
        config=ClockSimulationConfig(sample_period_ns=10_000_000),
    )


def test_clock_frames_tracker_and_per_run_fairness(monkeypatch):
    monkeypatch.setattr(
        "openfreqbench.profiling.memory._rss_bytes",
        lambda: 12_000_000,
    )
    budgets = Budgets(latency_ms_p95=0.01, rss_peak_mb=20, window_s=1)
    run = capture_resource_run(
        "estimator-a",
        "small-scenario",
        "budget-a",
        budgets,
        _clock_result,
        sample_interval_s=0.001,
    )
    summary = summarize_resource_runs([run])
    assert summary.loc[0, "method"] == "estimator-a"
    assert summary.loc[0, "scenario"] == "small-scenario"
    assert summary.loc[0, "budget_id"] == "budget-a"
    assert summary.loc[0, "latency_ms_p95"] == pytest.approx(0.00195)
    assert summary.loc[0, "rss_peak_mb"] == pytest.approx(12)
    assert evaluate_resource_runs([run]).passed


def test_missing_frame_measurement_and_failed_runs_cannot_pass():
    budgets = Budgets(latency_ms_p95=1, rss_peak_mb=20)
    no_delivery = ResourceRun(
        "method",
        "scenario",
        "budget",
        budgets,
        _clock_result(delivery=False),
        {"rss_peak_bytes": 1_000_000},
    )
    summary = summarize_resource_runs([no_delivery])
    assert np.isnan(summary.loc[0, "latency_ms_p95"])
    outcome = evaluate_resource_runs([no_delivery])
    assert not outcome.passed
    assert "latency_ms_p95=NaN/Inf" in outcome.reasons[0]

    failed = ResourceRun(
        "method",
        "scenario",
        "budget",
        budgets,
        None,
        {},
        error="simulation failed",
    )
    failed_result = evaluate_resource_runs([failed])
    assert not failed_result.passed
    assert (
        failed_result.details.loc[0, "rss_peak_mb"]
        != failed_result.details.loc[0, "rss_peak_mb"]
    )


def test_capture_propagates_runner_failure(monkeypatch):
    monkeypatch.setattr("openfreqbench.profiling.memory._rss_bytes", lambda: 1)
    with pytest.raises(RuntimeError, match="failed"):
        capture_resource_run(
            "method",
            "scenario",
            "budget",
            Budgets(window_s=1),
            lambda: (_ for _ in ()).throw(RuntimeError("failed")),
            sample_interval_s=0.001,
        )
