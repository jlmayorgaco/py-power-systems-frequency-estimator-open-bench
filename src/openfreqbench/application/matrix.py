"""Exploratory registry matrix, independent of the signed paired study protocol."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from itertools import product
import math
from pathlib import Path
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.identity import array_id, digest
from openfreqbench.application.matrix_freshness import (
    FRESHNESS_COLUMNS,
    FreshnessRecorder,
)
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.matrix_checkpoint import MatrixCheckpoint
from openfreqbench.io.trace_store import file_hash
from openfreqbench.metrics.freshness import SCHEMA as FRESHNESS_SCHEMA
from openfreqbench.scenarios.g4.e18_chamorro_event import ChamorroFaultScenario
from openfreqbench.scenarios.matrix import build_case
from openfreqbench.scenarios.registry import ScenarioRegistry

Array = np.ndarray[Any, Any]
Row = dict[str, Any]
PLAYBACK = "G4_E18_Chamorro_Event"
DEFAULT_WEIGHTS = Path("legacy_sgsma/pi_gru_pmu.pt")


def _selection(names: list[str], registry: list[str]) -> list[str]:
    if len(set(names)) != len(names):
        raise ValueError("Duplicate selection")
    if unknown := sorted(set(names) - set(registry)):
        raise ValueError(f"Unknown registry IDs: {unknown}")
    return sorted(names or registry)


def plan_matrix(
    methods: list[str],
    scenarios: list[str],
    seed: int,
    trials: int,
    *,
    freshness: bool = False,
) -> Row:
    """Resolve a stable, explicit Cartesian product before doing any computation.

    ``freshness`` adds the key that asks for the ``output-freshness-v1`` columns.
    Without it the plan and every identity derived from it stay as they were.
    """
    if type(trials) is not int or not 1 <= trials <= 10000:
        raise ValueError("Expected 1 to 10000 trials")
    if type(seed) is not int or not 0 <= seed <= 2**32 - trials:
        raise ValueError("Trial seeds must be unsigned 32-bit integers")
    names = _selection(methods, EstimatorRegistry.list_names())
    cases = _selection(scenarios, ScenarioRegistry.list_names())
    plan: Row = {
        "schema": "ofb-matrix-plan-v1",
        "methods": names,
        "scenarios": cases,
        "seed": seed,
        "trials": trials,
        "cells": len(names) * len(cases) * trials,
        "policy": "phase-a-causal-v1",
    }
    if freshness:
        plan["freshness"] = FRESHNESS_SCHEMA
    return plan


@dataclass(frozen=True)
class Task:
    scenario: str
    seed: int
    methods: list[str]
    playback: Path | None
    weights: Path
    freshness: bool = False


def _observations(task: Task) -> tuple[Row, Array, Array, Array]:
    case = build_case(task.scenario, task.seed, task.playback)
    fs = float(case.state.fs_hz)
    nominal = float(case.state.f_nom_hz)
    v, times, truth = case.v[:, 0], case.t, case.f_true
    # Causal, one-sided filtering before decimation. No score or time-shift
    # correction is ever inferred for replay data without a frequency trace.
    factor = 1
    if task.scenario == PLAYBACK and fs > 10000:
        from scipy.signal import firwin, lfilter

        factor = round(fs / 10000)
        if factor < 2 or not math.isclose(fs / factor, 10000):
            raise ValueError("Playback rate must be an integer multiple of 10 kHz")
        kernel = firwin(20 * factor + 1, 1 / factor, window=("kaiser", 5.0))
        v = lfilter(kernel, [1.0], v)[::factor]
        times, truth = times[::factor], truth[::factor]
        fs /= factor
    if not np.isfinite(times).all() or not np.isfinite(v).all():
        raise ValueError("Nonfinite observation or timestamp")
    source = case.schema
    unit = source["voltage_unit"]
    if task.scenario == PLAYBACK and source["input_kind"] == "simulated":
        # The archived Case 7 file is in source units. Reserve a disjoint
        # calibration prefix and expose no future samples to any estimator.
        cut = round(0.1 * fs)
        base = math.sqrt(2 * float(np.mean(v[:cut] ** 2)))
        if not math.isfinite(base) or base <= 0 or cut >= len(v):
            raise ValueError("Insufficient calibration support in Case 7")
        v, times, truth = v[cut:] / base, times[cut:], truth[cut:]
        unit = "pu"
    observation_id = digest([array_id(times), array_id(v), fs, nominal])
    return (
        {
            "scenario": task.scenario,
            "seed": task.seed,
            "samples": len(v),
            "sample_rate_hz": fs,
            "nominal_hz": nominal,
            "input_sha256": observation_id,
            "reference_sha256": array_id(truth) if np.isfinite(truth).any() else None,
            "reference_kind": source["reference_kind"],
            "input_kind": source["input_kind"],
            "observation": source["observation"],
            "voltage_unit": unit,
            "decimation": factor,
            "filter_delay_samples": 10 if factor > 1 else 0,
        },
        times,
        v,
        truth,
    )


def _predict(
    name: str,
    times: Array,
    voltage: Array,
    fs: float,
    nominal: float,
    weights: Path,
    *,
    rocof: Array | None = None,
    freshness: bool = False,
) -> tuple[Row, Array]:
    """Only observations, public settings and optional model parameters cross this boundary."""
    row: Row = {
        "method": name,
        "latency_samples": None,
        "valid": 0,
        "valid_fraction": 0.0,
        "first_valid_sample": None,
        "weights_sha256": None,
        "reason": None,
    }
    if freshness:
        row.update(dict.fromkeys(FRESHNESS_COLUMNS))
    predictions = np.full(len(voltage), np.nan)
    if rocof is not None:
        if rocof.shape != predictions.shape or rocof.dtype.kind != "f":
            raise ValueError("Expected one floating ROCOF output per voltage sample")
        rocof.fill(np.nan)
    settings: Row = {"fs": fs}
    defaults = EstimatorRegistry.get(name).default_config()
    if "nominal_hz" in defaults or name == "RDFT":
        settings["nominal_hz"] = nominal
    if "f_nom" in defaults:
        settings["f_nom"] = nominal
    if name == "PI_GRU":
        settings.update(window_size=100, hop_size=100)
    identity = {**defaults, **settings}
    if name == "UKF":
        identity["sigma_points"] = "lower-cholesky-columns-v2"
    row["config_sha256"] = digest(identity)
    if EstimatorRegistry.is_scaffold(name):
        row["reason"] = "unimplemented"
        return row, predictions
    if name == "PI_GRU":
        if not weights.is_file():
            row["reason"] = "missing PI-GRU weights"
            return row, predictions
        row["weights_sha256"] = file_hash(weights)
        settings["weights_path"] = str(weights)
    estimator = EstimatorRegistry.build(name, config=settings)
    if name == "PI_GRU" and not getattr(estimator, "is_valid", False):
        row["reason"] = "missing optional PI-GRU runtime"
        return row, predictions
    row["latency_samples"] = int(estimator.structural_latency_samples())
    recorder = FreshnessRecorder(estimator) if freshness else None
    for i, (t, v) in enumerate(zip(times.tolist(), voltage.tolist(), strict=True)):
        output = estimator.update(v, t)
        if recorder:
            recorder.see(output)
        if output.valid:
            if not math.isfinite(output.frequency_hz):
                raise ValueError("Non-finite output marked valid")
            predictions[i] = output.frequency_hz
            if rocof is not None and math.isfinite(output.rocof_hz_s):
                rocof[i] = output.rocof_hz_s
    if recorder:
        row.update(recorder.summary(times, voltage))
    indices = np.flatnonzero(np.isfinite(predictions))
    row["valid"] = len(indices)
    row["valid_fraction"] = len(indices) / len(times)
    if len(indices):
        row["first_valid_sample"] = int(indices[0])
    else:
        row["reason"] = "no valid estimates"
    return row, predictions


def _case(task: Task) -> list[Row]:
    with threadpool_limits(limits=1):
        try:
            shared, times, v, reference = _observations(task)
        except Exception as exc:
            return [
                dict(
                    scenario=task.scenario,
                    seed=task.seed,
                    method=name,
                    status="case_error",
                    reason=type(exc).__name__,
                    rmse_hz=None,
                    common_rmse_hz=None,
                )
                for name in task.methods
            ]
        results = []
        traces = []
        common = np.isfinite(reference)
        for name in task.methods:
            try:
                row, y = _predict(
                    name,
                    times,
                    v,
                    shared["sample_rate_hz"],
                    shared["nominal_hz"],
                    task.weights,
                    freshness=task.freshness,
                )
                mask = np.isfinite(y)
                if row["reason"]:
                    status = (
                        "invalid"
                        if row["reason"] == "no valid estimates"
                        else "unavailable"
                    )
                elif not shared["reference_sha256"]:
                    status = "observed"
                else:
                    status = "scored"
                    common &= mask
                row.update(
                    status=status,
                    prediction_sha256=array_id(y),
                    valid_mask_sha256=array_id(mask),
                )
            except Exception as exc:
                row = dict(
                    method=name,
                    status="method_error",
                    reason=type(exc).__name__,
                )
                y = np.full(len(times), np.nan)
            results.append({**shared, **row})
            traces.append(y)
        support = (
            int(common.sum())
            if any(row["status"] == "scored" for row in results)
            else 0
        )
        common_indices = np.flatnonzero(common)
        common_id = array_id(common) if support else None
        for row, y in zip(results, traces, strict=True):
            row.update(
                scored_samples=0,
                rmse_hz=None,
                common_samples=0,
                common_rmse_hz=None,
                common_first_sample=None,
                common_last_sample=None,
                common_mask_sha256=None,
            )
            if row["status"] == "scored":
                mask = np.isfinite(y) & np.isfinite(reference)
                row.update(
                    scored_samples=int(mask.sum()),
                    rmse_hz=_rmse(y, reference, mask),
                    common_samples=support,
                    common_mask_sha256=common_id,
                    common_first_sample=int(common_indices[0]) if support else None,
                    common_last_sample=int(common_indices[-1]) if support else None,
                    common_rmse_hz=_rmse(y, reference, common) if support else None,
                )
        return results


def _rmse(y: Array, reference: Array, mask: Array) -> float:
    return float(np.sqrt(np.mean(np.square(y[mask] - reference[mask]))))


def evaluate_matrix(
    plan: Row,
    workers: int = 1,
    playback: Path | None = None,
    weights: Path = DEFAULT_WEIGHTS,
    checkpoint: Path | None = None,
) -> list[Row]:
    """Run each realization once. Bound queued tasks and preserve plan order."""
    if not 1 <= workers <= 32:
        raise ValueError("Expected 1 to 32 workers")
    cache = None
    if checkpoint is not None:
        cache = MatrixCheckpoint(
            checkpoint,
            plan,
            (
                (playback or Path(ChamorroFaultScenario.csv_path))
                if PLAYBACK in plan["scenarios"]
                else None
            ),
            weights if "PI_GRU" in plan["methods"] else None,
        )
    tasks = (
        Task(name, seed, plan["methods"], playback, weights, "freshness" in plan)
        for name, seed in product(
            plan["scenarios"],
            range(plan["seed"], plan["seed"] + plan["trials"]),
        )
    )
    count = min(workers, len(plan["scenarios"]) * plan["trials"])
    with ProcessPoolExecutor(max_workers=count) if count > 1 else nullcontext() as pool:
        rows = [
            r for group in _ordered_groups(tasks, cache, pool, count) for r in group
        ]
    if cache:
        cache.verify_sources()
    return rows


def _ordered_groups(
    tasks: Iterator[Task],
    cache: MatrixCheckpoint | None,
    pool: ProcessPoolExecutor | None,
    workers: int,
) -> Iterator[list[Row]]:
    pending: deque[tuple[Task, Future[list[Row]] | list[Row], bool]] = deque()

    def consume() -> list[Row]:
        task, result, hit = pending.popleft()
        rows = result.result() if isinstance(result, Future) else result
        if cache and not hit:
            cache.save(task.scenario, task.seed, rows)
        return rows

    for task in tasks:
        saved = cache.read(task.scenario, task.seed) if cache else None
        if saved is not None:
            pending.append((task, saved, True))
        else:
            pending.append(
                (task, pool.submit(_case, task) if pool else _case(task), False),
            )
        if len(pending) >= (2 * workers if pool else 1):
            yield consume()
    while pending:
        yield consume()
