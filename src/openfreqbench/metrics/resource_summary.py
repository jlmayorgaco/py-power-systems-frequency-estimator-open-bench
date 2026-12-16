"""Per-frame clock and process-resource summaries for fairness evaluation."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import math
import time
from typing import Any

import numpy as np
import pandas as pd

from openfreqbench.application.clock_simulation import ClockSimulationResult
from openfreqbench.metrics.fairness import FairnessResult, evaluate_fairness
from openfreqbench.profiling.memory import track_peak_resources
from openfreqbench.scenarios.suite import Budgets


@dataclass(frozen=True)
class ResourceRun:
    """One method/scenario/budget observation and its frame/resource data."""

    method: str
    scenario: str
    budget_id: str
    budgets: Budgets
    clock_result: ClockSimulationResult | None
    resources: Mapping[str, Any]
    window_s: float | None = None
    error: str | None = None


def capture_resource_run(
    method: str,
    scenario: str,
    budget_id: str,
    budgets: Budgets,
    run: Callable[[], ClockSimulationResult],
    *,
    sample_interval_s: float = 0.01,
) -> ResourceRun:
    """Run a clock study under the RSS tracker and preserve its measured window."""
    resources: dict[str, Any] = {}
    start_ns = time.perf_counter_ns()
    with track_peak_resources(resources, sample_interval_s=sample_interval_s):
        result = run()
    elapsed_s = (time.perf_counter_ns() - start_ns) / 1_000_000_000
    if not isinstance(result, ClockSimulationResult):
        raise TypeError("run must return ClockSimulationResult")
    return ResourceRun(
        method,
        scenario,
        budget_id,
        budgets,
        result,
        resources,
        window_s=elapsed_s,
    )


def summarize_resource_runs(runs: Iterable[ResourceRun]) -> pd.DataFrame:
    """Make one fairness row per method, scenario, and budget observation.

    Latency is computed per reported frame as delivery delay plus that frame's
    measured estimator TTE. A missing delivery or TTE in any reported frame
    makes the run latency missing, so partial measurements cannot pass silently.
    RSS comes from the process resource tracker and is converted from bytes to MB.
    """
    rows: list[dict[str, object]] = []
    for run in runs:
        latency_ms_p95 = math.nan
        result = run.clock_result
        if result is not None and run.error is None:
            frames = result.reported_rows
            if frames and all(
                frame.status == "processed"
                and frame.measured_tte_ns is not None
                and frame.t_delivery_ns is not None
                for frame in frames
            ):
                per_frame_ms = [
                    (frame.t_delivery_ns - frame.t_sim_ns + frame.measured_tte_ns)
                    / 1_000_000
                    for frame in frames
                    if frame.t_delivery_ns is not None
                    and frame.measured_tte_ns is not None
                ]
                latency_ms_p95 = float(np.percentile(per_frame_ms, 95))
        rss_bytes = run.resources.get("rss_peak_bytes")
        rss_peak_mb = (
            float(rss_bytes) / 1_000_000
            if isinstance(rss_bytes, int | float)
            and not isinstance(rss_bytes, bool)
            and math.isfinite(rss_bytes)
            else math.nan
        )
        rows.append(
            {
                "method": run.method,
                "scenario": run.scenario,
                "budget_id": run.budget_id,
                "window_s": run.window_s if run.window_s is not None else math.nan,
                "latency_ms_p95": latency_ms_p95,
                "rss_peak_mb": rss_peak_mb,
                "error": run.error,
            },
        )
    return pd.DataFrame(
        rows,
        columns=[
            "method",
            "scenario",
            "budget_id",
            "window_s",
            "latency_ms_p95",
            "rss_peak_mb",
            "error",
        ],
    )


def evaluate_resource_runs(runs: Iterable[ResourceRun]) -> FairnessResult:
    """Evaluate each run with its own declared budget and retain run identity."""
    materialized = tuple(runs)
    if not materialized:
        raise ValueError("At least one resource run is required")
    summaries = summarize_resource_runs(materialized)
    details: list[pd.DataFrame] = []
    reasons: list[str] = []
    for index, run in enumerate(materialized):
        summary = summaries.iloc[[index]].drop(columns="error")
        result = evaluate_fairness(summary, run.budgets)
        details.append(result.details)
        reasons.extend(result.reasons)
    combined = pd.concat(details, ignore_index=True)
    unique_reasons = list(dict.fromkeys(reasons))
    return FairnessResult(not unique_reasons, unique_reasons, combined)
