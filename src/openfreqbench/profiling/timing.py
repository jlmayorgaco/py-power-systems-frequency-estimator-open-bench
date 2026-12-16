"""
openfreqbench/profiling/timing.py

TimingHarness: measures wall-clock time of estimator.run() externally.
Timing must NOT happen inside BaseEstimator._step() or step().
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import pairwise
import math
from numbers import Real
import time
from typing import Any, TypeVar

import numpy as np

from openfreqbench.estimators._base import BaseEstimator

T = TypeVar("T")


def now_ns() -> int:
    """Return monotonic wall time in nanoseconds with an older-runtime fallback."""
    clock = getattr(time, "perf_counter_ns", None)
    if callable(clock):
        try:
            return int(clock())
        except (NotImplementedError, OSError):
            pass
    return int(time.perf_counter() * 1_000_000_000)


def cpu_now_ns() -> int:
    """Return process CPU time in nanoseconds, falling back to second precision."""
    clock = getattr(time, "process_time_ns", None)
    if callable(clock):
        try:
            return int(clock())
        except (NotImplementedError, OSError):
            pass
    fallback = getattr(time, "process_time", None)
    if not callable(fallback):
        fallback = getattr(time, "clock", None)
    if not callable(fallback):
        raise RuntimeError("No process CPU clock is available")
    return int(fallback() * 1_000_000_000)


@dataclass(slots=True)
class Measurement:
    """One block measurement, with no per-sample event allocation."""

    result: Any = None
    t_wall_ns: int = 0
    t_cpu_ns: int = 0


@contextmanager
def measure_cm() -> Iterator[Measurement]:
    """Measure one caller-delimited block and fill its timings on exit."""
    measured = Measurement()
    wall_start = now_ns()
    cpu_start = cpu_now_ns()
    try:
        yield measured
    finally:
        measured.t_wall_ns = max(0, now_ns() - wall_start)
        measured.t_cpu_ns = max(0, cpu_now_ns() - cpu_start)


def measure(fn: Callable[..., T], *args: Any, **kwargs: Any) -> Measurement:
    """Call a function once and return its value plus wall/process CPU durations."""
    with measure_cm() as measured:
        measured.result = fn(*args, **kwargs)
    return measured


def summarize_tte(
    values_ns: Any,
    bins_ms: int | list[float] | tuple[float, ...] | None = None,
) -> dict[str, Any]:
    """Summarize time-to-event durations in milliseconds with an optional histogram."""
    raw = list(values_ns)
    values_ms = []
    for value in raw:
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError(
                "TTE values must be finite nonnegative numbers in nanoseconds",
            )
        numeric = float(value)
        if not math.isfinite(numeric) or numeric < 0:
            raise ValueError(
                "TTE values must be finite nonnegative numbers in nanoseconds",
            )
        values_ms.append(numeric / 1_000_000.0)
    if values_ms:
        data = np.asarray(values_ms, dtype=np.float64)
        result: dict[str, Any] = {
            "count": len(values_ms),
            "mean_ms": float(np.mean(data)),
            "p50_ms": float(np.percentile(data, 50)),
            "p90_ms": float(np.percentile(data, 90)),
            "p95_ms": float(np.percentile(data, 95)),
            "p99_ms": float(np.percentile(data, 99)),
            "max_ms": float(np.max(data)),
        }
    else:
        result = {
            "count": 0,
            "mean_ms": None,
            "p50_ms": None,
            "p90_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "max_ms": None,
        }
    histogram = None
    if bins_ms is not None:
        if isinstance(bins_ms, bool):
            raise ValueError("bins_ms must be a positive bin count or increasing edges")
        if isinstance(bins_ms, int):
            if bins_ms < 1:
                raise ValueError("bins_ms must be positive")
            histogram_bins: int | list[float] = bins_ms
            edges = None
        else:
            edges = [float(edge) for edge in bins_ms]
            if (
                len(edges) < 2
                or not all(math.isfinite(edge) for edge in edges)
                or any(right <= left for left, right in pairwise(edges))
            ):
                raise ValueError(
                    "Histogram edges must be finite and strictly increasing",
                )
            histogram_bins = edges
        counts, actual_edges = np.histogram(values_ms, bins=histogram_bins)
        histogram = {
            "edges_ms": [float(edge) for edge in actual_edges],
            "counts": [int(count) for count in counts],
        }
    result["histogram_ms"] = histogram
    return result


@dataclass
class TimingHarness:
    history_us: list[float] = field(default_factory=list)
    history_peak_mem_b: list[int | None] = field(default_factory=list)

    def timed_run(
        self,
        estimator: BaseEstimator,
        v_array: np.ndarray[Any, Any],
    ) -> tuple[np.ndarray[Any, Any], float]:
        import gc
        import tracemalloc

        gc_was_enabled = gc.isenabled()
        tracing_was_active = tracemalloc.is_tracing()
        if gc_was_enabled:
            gc.disable()
        started_tracing = False
        try:
            if not tracing_was_active:
                tracemalloc.start()
                started_tracing = True
            measured = measure(estimator.run, v_array)
            if tracing_was_active:
                peak_mem = None
            else:
                _, peak_mem = tracemalloc.get_traced_memory()
            self.history_us.append(measured.t_wall_ns / 1e3)
            self.history_peak_mem_b.append(peak_mem)
            return measured.result, measured.t_wall_ns / 1e9
        finally:
            if started_tracing and tracemalloc.is_tracing():
                tracemalloc.stop()
            if gc_was_enabled and not gc.isenabled():
                gc.enable()

    def mean_us(self) -> float:
        return float(np.mean(self.history_us)) if self.history_us else float("nan")

    def reset_history(self) -> None:
        self.history_us.clear()
        self.history_peak_mem_b.clear()
