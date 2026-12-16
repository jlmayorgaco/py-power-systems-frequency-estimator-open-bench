"""Process RSS and approximate tracked-object memory for scoped profiling."""

from __future__ import annotations

from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
import gc
import math
import sys
import threading
from typing import Any


def _rss_bytes() -> int | None:
    try:
        import psutil

        return int(psutil.Process().memory_info().rss)
    except (ImportError, OSError, AttributeError):
        return None


def _tracked_object_bytes() -> int:
    """Approximate bytes in GC-tracked objects; excludes most native buffers."""
    try:
        return sum(sys.getsizeof(item) for item in gc.get_objects())
    except (RuntimeError, ReferenceError):
        return 0


@contextmanager
def track_peak_resources(
    scope_dict: MutableMapping[str, Any],
    *,
    sample_interval_s: float = 0.01,
) -> Iterator[None]:
    """Sample RSS and estimated Python object bytes while a block executes.

    The mapping is populated in ``finally`` with absolute peak RSS, peak
    estimated GC-tracked object bytes, baseline values, and measurement limits.
    Garbage collection and tracemalloc state are left untouched.
    """
    if not math.isfinite(sample_interval_s) or sample_interval_s <= 0:
        raise ValueError("sample_interval_s must be positive")
    stop = threading.Event()
    lock = threading.Lock()
    rss_start = _rss_bytes()
    obj_start = _tracked_object_bytes()
    rss_peak = rss_start
    obj_peak = obj_start

    def sample() -> None:
        nonlocal rss_peak, obj_peak
        while not stop.wait(sample_interval_s):
            rss = _rss_bytes()
            objects = _tracked_object_bytes()
            with lock:
                if rss is not None:
                    rss_peak = rss if rss_peak is None else max(rss_peak, rss)
                obj_peak = max(obj_peak, objects)

    sampler = threading.Thread(target=sample, name="ofb-memory-sampler", daemon=True)
    sampler.start()
    try:
        yield
    finally:
        stop.set()
        sampler.join()
        rss_final = _rss_bytes()
        obj_final = _tracked_object_bytes()
        with lock:
            if rss_final is not None:
                rss_peak = rss_final if rss_peak is None else max(rss_peak, rss_final)
            obj_peak = max(obj_peak, obj_final)
            scope_dict["rss_start_bytes"] = rss_start
            scope_dict["rss_peak_bytes"] = rss_peak
            scope_dict["rss_delta_peak_bytes"] = (
                None
                if rss_start is None or rss_peak is None
                else max(0, rss_peak - rss_start)
            )
            scope_dict["obj_start_bytes_estimated"] = obj_start
            scope_dict["obj_peak_bytes"] = obj_peak
            scope_dict["obj_delta_peak_bytes_estimated"] = max(0, obj_peak - obj_start)
            scope_dict["memory_measurement"] = (
                "process RSS via psutil; Python GC-tracked sys.getsizeof estimate"
            )
            scope_dict["memory_limitations"] = (
                "sampling may miss short-lived peaks",
                "object estimate includes GC-tracked objects only and is not total Python heap size",
                "native allocations are reflected in RSS but not in object estimate",
            )
