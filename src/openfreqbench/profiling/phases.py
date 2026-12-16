"""Repeatable phase profiling kept separate from scientific trial execution."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
import math
import platform
import time
import tracemalloc
from typing import Any, Literal, TypeVar

import numpy as np

from openfreqbench.application.identity import digest

PhaseName = Literal["initialization", "processing", "close"]
PhaseStatus = Literal["ok", "error", "skipped"]
T = TypeVar("T")


@dataclass(frozen=True)
class PhaseRecord:
    repetition: int
    phase: PhaseName
    status: PhaseStatus
    wall_seconds: float | None
    cpu_seconds: float | None
    peak_tracemalloc_bytes: int | None
    memory_method: str
    error_type: str | None = None
    diagnostic: str | None = None


@dataclass(frozen=True)
class PhaseSummary:
    phase: PhaseName
    planned: int
    completed: int
    failed: int
    skipped: int
    wall_median_seconds: float | None
    cpu_median_seconds: float | None
    memory_median_bytes: float | None


@dataclass(frozen=True)
class ProfileReport:
    recipe_id: str
    trace_sha256: str
    configuration_sha256: str
    repetitions: int
    environment: Mapping[str, str]
    limitations: tuple[str, ...]
    records: tuple[PhaseRecord, ...]
    summary: tuple[PhaseSummary, ...]


@dataclass(frozen=True)
class ScientificPass:
    """One matrix evaluation; performance cost is intentionally absent."""

    result: Any
    cost_seconds: None = None


def run_scientific_once(process: Callable[[], T]) -> ScientificPass:
    """Call the scientific estimator exactly once without collecting timing data."""
    return ScientificPass(process())


def _environment() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "numpy": np.__version__,
        "platform": platform.system() + " " + platform.machine(),
        "cpu_clock": "time.process_time_ns",
        "wall_clock": "time.perf_counter_ns",
        "memory": "tracemalloc peak Python allocations; excludes native allocations",
    }


def _timed(
    repetition: int,
    phase: PhaseName,
    callback: Callable[[], Any],
) -> tuple[PhaseRecord, Any]:
    memory_method = "tracemalloc peak Python allocations"
    if tracemalloc.is_tracing():
        memory_method = "unavailable: pre-existing tracemalloc session preserved"
        peak_before = None
    else:
        tracemalloc.start()
        peak_before = 0
    cpu_start = time.process_time_ns()
    wall_start = time.perf_counter_ns()
    error: Exception | None = None
    value = None
    try:
        value = callback()
    except Exception as exc:
        error = exc
    wall_seconds = (time.perf_counter_ns() - wall_start) / 1e9
    cpu_seconds = (time.process_time_ns() - cpu_start) / 1e9
    peak_bytes: int | None = None
    if peak_before is not None:
        _, peak = tracemalloc.get_traced_memory()
        peak_bytes = int(peak - peak_before)
        tracemalloc.stop()
    return (
        PhaseRecord(
            repetition,
            phase,
            "error" if error else "ok",
            wall_seconds,
            cpu_seconds,
            peak_bytes,
            memory_method,
            type(error).__name__ if error else None,
            str(error)[:240] if error else None,
        ),
        value,
    )


def _summary(
    records: tuple[PhaseRecord, ...],
    repetitions: int,
) -> tuple[PhaseSummary, ...]:
    result = []
    for phase in ("initialization", "processing", "close"):
        phase_records = [record for record in records if record.phase == phase]
        counts = Counter(record.status for record in phase_records)

        def median(
            field: str,
            selected: list[PhaseRecord] = phase_records,
        ) -> float | None:
            values = [
                getattr(record, field) for record in selected if record.status == "ok"
            ]
            values = [
                float(value)
                for value in values
                if value is not None and math.isfinite(value)
            ]
            return float(np.median(values)) if values else None

        memory_values = [
            record.peak_tracemalloc_bytes
            for record in phase_records
            if record.status == "ok" and record.peak_tracemalloc_bytes is not None
        ]
        result.append(
            PhaseSummary(
                phase,
                repetitions,
                counts["ok"],
                counts["error"],
                counts["skipped"],
                median("wall_seconds"),
                median("cpu_seconds"),
                float(np.median(memory_values)) if memory_values else None,
            ),
        )
    return tuple(result)


def profile_repetitions(
    initialize: Callable[[Any, Mapping[str, Any]], T],
    process: Callable[[T, Any, Mapping[str, Any]], Any],
    close: Callable[[T], Any],
    *,
    trace: Any,
    trace_sha256: str,
    configuration: Mapping[str, Any],
    repetitions: int,
    recipe_id: str,
) -> ProfileReport:
    """Measure identical selected-trace repetitions with phase-specific outcomes.

    This profiling recipe is separate from scientific matrix execution. Each
    callback receives a deep-copied trace/configuration; measured failures remain
    records and are excluded from successful timing summaries.
    """
    if type(repetitions) is not int or repetitions < 1:
        raise ValueError("repetitions must be a positive integer")
    if not recipe_id.strip() or len(trace_sha256) != 64:
        raise ValueError("Expected a recipe ID and SHA-256 trace identity")
    try:
        int(trace_sha256, 16)
    except ValueError as exc:
        raise ValueError("trace_sha256 must be hexadecimal") from exc
    config_hash = digest(configuration)
    records: list[PhaseRecord] = []
    for repetition in range(repetitions):
        trace_copy = deepcopy(trace)
        config_copy = deepcopy(dict(configuration))

        def initialize_once(
            trace_value: Any = trace_copy,
            config_value: dict[str, Any] = config_copy,
        ) -> T:
            return initialize(deepcopy(trace_value), deepcopy(config_value))

        init_record, state = _timed(
            repetition,
            "initialization",
            initialize_once,
        )
        records.append(init_record)
        if init_record.status == "error":
            records.extend(
                (
                    PhaseRecord(
                        repetition,
                        "processing",
                        "skipped",
                        None,
                        None,
                        None,
                        "not run",
                    ),
                    PhaseRecord(
                        repetition,
                        "close",
                        "skipped",
                        None,
                        None,
                        None,
                        "not run",
                    ),
                ),
            )
            continue

        def process_once(
            state_value: T = state,
            trace_value: Any = trace_copy,
            config_value: dict[str, Any] = config_copy,
        ) -> Any:
            return process(state_value, deepcopy(trace_value), deepcopy(config_value))

        process_record, _ = _timed(
            repetition,
            "processing",
            process_once,
        )
        records.append(process_record)

        def close_once(state_value: T = state) -> Any:
            return close(state_value)

        close_record, _ = _timed(repetition, "close", close_once)
        records.append(close_record)
    frozen_records = tuple(records)
    limitations = (
        "CPU time is process-wide and may include concurrent work",
        "tracemalloc excludes native allocations and is unavailable if already active",
        "No hostname, user name, or private path is recorded",
    )
    return ProfileReport(
        recipe_id,
        trace_sha256.lower(),
        config_hash,
        repetitions,
        _environment(),
        limitations,
        frozen_records,
        _summary(frozen_records, repetitions),
    )
