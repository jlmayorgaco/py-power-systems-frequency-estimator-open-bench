"""Collect local evidence for FFT/Goertzel baselines and the frozen 6-method pilot.

Update timings are observational service times, not end-to-end delivery latency.
The pilot does not persist direct RoCoF or per-method RSS, so those fields remain
explicitly unevaluable in the resulting summary.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import numpy as np

from openfreqbench.cli.commands.pilot import _execute, load_pilot
from openfreqbench.core.registry import EstimatorRegistry
from openfreqbench.profiling.memory import track_peak_resources

REPO_ROOT = Path(__file__).resolve().parents[1]
FRAME_SUITE = REPO_ROOT / "examples" / "suites" / "smoke_m6.yaml"
PILOT_RECIPE = REPO_ROOT / "examples" / "pilot_6x8.yaml"


class _TimedEstimator:
    def __init__(
        self,
        estimator: Any,
        method: str,
        timings: dict[str, list[int]],
    ) -> None:
        self._estimator = estimator
        self._records = timings.setdefault(method, [])

    def update(self, *args: Any, **kwargs: Any) -> Any:
        start = time.perf_counter_ns()
        try:
            return self._estimator.update(*args, **kwargs)
        finally:
            self._records.append(time.perf_counter_ns() - start)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._estimator, name)


def _run_timed_pilot(
    data: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, list[int]]]:
    timings: dict[str, list[int]] = {}

    def timed_build(name: str, *, config: dict[str, Any]) -> _TimedEstimator:
        estimator = EstimatorRegistry.build(name, config=config)
        return _TimedEstimator(estimator, name, timings)

    return _execute(data, factory=timed_build), timings


def _percentiles(values: list[int]) -> dict[str, float] | None:
    if not values:
        return None
    data = np.asarray(values, dtype=np.float64)
    if not np.isfinite(data).all():
        return None
    return {
        "p50_ns": float(np.percentile(data, 50)),
        "p95_ns": float(np.percentile(data, 95)),
        "mean_ns": float(np.mean(data)),
    }


def _pilot_method_evidence(
    results: dict[str, Any],
    timings: dict[str, list[int]],
    resources: dict[str, Any],
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    method_names = list(results["protocol"].get("methods", []))
    if not method_names:
        method_names = list(load_pilot(PILOT_RECIPE)["methods"])
    for method in method_names:
        rows = [row for row in results["results"] if row["case"]["method"] == method]
        successful = [row for row in rows if row.get("rmse_hz") is not None]
        values = timings.get(method, [])
        output[method] = {
            "category": EstimatorRegistry.get(method).SPEC.family,
            "eligible_rows": len(rows),
            "successful_rows": len(successful),
            "frequency_rmse_hz_by_seed_scenario": [
                {
                    "family": row["case"]["family"],
                    "seed": row["seed"],
                    "rmse_hz": row.get("rmse_hz"),
                    "coverage": row.get("coverage"),
                }
                for row in rows
            ],
            "update_wall_tte_ns": _percentiles(values),
            "update_timing_source": "observed perf_counter_ns around update; instrumentation overhead included",
            "latency_ms_p95": None,
            "latency_status": "unevaluable_missing_per_frame_t_delivery",
            "rocof_rmse_hz_s": None,
            "rocof_status": "unevaluable_no_direct_rocof_trace_in_pilot_output",
            "rss_peak_mb": None,
            "rss_status": "unevaluable_per_method_rss_not_collected",
            "process_rss_peak_bytes_shared_scope": resources.get("rss_peak_bytes"),
        }
    return output


def _frame_baseline_rows(profile_csv: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with profile_csv.open(encoding="utf8", newline="") as stream:
        for raw in csv.DictReader(stream):
            row: dict[str, Any] = dict(raw)
            for field in (
                "snr_db",
                "n",
                "fe_abs_p95_hz",
                "interval_rfe_abs_p95_hz_s",
                "alg_latency_s",
                "avg_tte_ms",
                "avg_cpu_ms",
            ):
                value = raw.get(field)
                row[field] = float(value) if value not in (None, "") else None
            row["category"] = "windowed spectral frame estimator"
            row["avg_tte_status"] = (
                "observed_wall_service_time"
                if row["avg_tte_ms"] is not None and row["avg_tte_ms"] > 0
                else "below_clock_resolution"
            )
            if row["avg_cpu_ms"] == 0:
                row["avg_cpu_ms"] = None
                row["avg_cpu_status"] = "below_clock_resolution"
            else:
                row["avg_cpu_status"] = "observed_process_cpu_time"
            row["direct_rocof_status"] = (
                "unevaluable_interval_rfe_is_not_instantaneous_rocof"
            )
            row["delivery_latency_status"] = "unevaluable_missing_t_delivery"
            row["per_method_rss_status"] = "unevaluable_not_collected_by_frame_profile"
            rows.append(row)
    return rows


def run(
    output: Path,
    *,
    recipe: Path = PILOT_RECIPE,
    frame_suite: Path = FRAME_SUITE,
) -> dict[str, Any]:
    """Run fixed baseline/pilot recipes and save only measured, scoped evidence."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    frame_output = output / "fft_goertzel"
    subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "profile_estimators.py"),
            "--output",
            str(frame_output),
            "--suite",
            str(frame_suite),
        ],
        check=True,
    )
    frame_summary = _frame_baseline_rows(frame_output / "profile.csv")

    data = load_pilot(recipe)
    resources: dict[str, Any] = {}
    with track_peak_resources(resources):
        start = time.perf_counter_ns()
        pilot_results, timings = _run_timed_pilot(data)
        wall_elapsed_ns = time.perf_counter_ns() - start
    methods = _pilot_method_evidence(pilot_results, timings, resources)
    payload = {
        "schema": "ofb-pilot-profile-evidence-v1",
        "source": "measured_local_run",
        "pilot_protocol": data["protocol"],
        "pilot_recipe_sha256": pilot_results["recipe_sha256"],
        "pilot_results_sha256": hashlib.sha256(
            json.dumps(
                pilot_results["results"],
                sort_keys=True,
                allow_nan=False,
            ).encode(),
        ).hexdigest(),
        "pilot_wall_elapsed_ns_for_whole_pilot": wall_elapsed_ns,
        "pilot_process_rss_peak_bytes": resources.get("rss_peak_bytes"),
        "pilot_process_rss_status": (
            "observed_process_scope"
            if resources.get("rss_peak_bytes") is not None
            else "unavailable"
        ),
        "metric_status": {
            "frequency_error": "observed_per_seed_per_declared_window",
            "frame_interval_rfe": "observed_for_FFTPeak_and_Goertzel; not instantaneous RoCoF",
            "direct_rocof": "unevaluable_missing_direct_estimator_rocof_output",
            "end_to_end_latency": "unevaluable_missing_t_delivery",
            "update_wall_tte": "observed_instrumented_service_time_for_six_methods",
            "process_peak_rss": resources.get("rss_peak_bytes"),
            "per_method_peak_rss": "unevaluable_not_attributed",
        },
        "pilot_methods": methods,
        "frame_baseline_profile_csv": "fft_goertzel/profile.csv",
        "frame_baselines": frame_summary,
        "limits": [
            "Update timing includes Python instrumentation overhead and is not end-to-end delivery latency.",
            "The pilot records no direct RoCoF output; interval error slopes are not relabelled as RoCoF.",
            "RSS is process-scope and is not attributed to individual estimators.",
            "CPU timings are observational and machine-specific.",
        ],
    }
    (output / "pilot-profile-evidence.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf8",
    )
    (output / "pilot-results.json").write_text(
        json.dumps(pilot_results, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf8",
    )
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recipe", type=Path, default=PILOT_RECIPE)
    parser.add_argument("--frame-suite", type=Path, default=FRAME_SUITE)
    args = parser.parse_args()
    report = run(args.output, recipe=args.recipe, frame_suite=args.frame_suite)
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
