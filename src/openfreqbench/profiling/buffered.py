"""Low-retention wall-clock timing for batches of estimator updates."""

from __future__ import annotations

import time

import numpy as np
from numpy.typing import NDArray


class BufferedBatchTimer:
    """Store elapsed processing time per batch in a fixed NumPy buffer.

    Start and stop once around a batch of real estimator updates. This keeps
    timing calls out of each frame and avoids a persistent Python object per
    frame or batch. Clock reads and temporary Python integers still occur.
    """

    __slots__ = ("_count", "_elapsed_ns", "_started_ns")

    def __init__(self, capacity: int) -> None:
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self._elapsed_ns: NDArray[np.uint64] = np.empty(capacity, dtype=np.uint64)
        self._count = 0
        self._started_ns: int | None = None

    @property
    def count(self) -> int:
        """Number of completed batches."""
        return self._count

    def start_batch(self) -> None:
        """Start timing a batch; call once before processing its frames."""
        if self._started_ns is not None:
            raise RuntimeError("A batch is already active")
        if self._count >= self._elapsed_ns.size:
            raise OverflowError("Timing buffer is full")
        self._started_ns = time.perf_counter_ns()

    def stop_batch(self) -> None:
        """Store elapsed wall time for the active batch."""
        started_ns = self._started_ns
        if started_ns is None:
            raise RuntimeError("No batch is active")
        elapsed_ns = time.perf_counter_ns() - started_ns
        self._elapsed_ns[self._count] = max(0, elapsed_ns)
        self._count += 1
        self._started_ns = None

    def elapsed_ns(self) -> NDArray[np.uint64]:
        """Return a copy of completed timings; call outside the hot loop."""
        if self._started_ns is not None:
            raise RuntimeError("Cannot read timings while a batch is active")
        values: NDArray[np.uint64] = np.array(
            self._elapsed_ns[: self._count],
            dtype=np.uint64,
            copy=True,
        )
        return values

    def summary(self) -> dict[str, int | float | None]:
        """Compute descriptive statistics outside the processing loop."""
        values = self._elapsed_ns[: self._count]
        if not self._count:
            return {"count": 0, "mean_ns": None, "p50_ns": None, "p95_ns": None}
        return {
            "count": self._count,
            "mean_ns": float(np.mean(values)),
            "p50_ns": float(np.percentile(values, 50)),
            "p95_ns": float(np.percentile(values, 95)),
        }
