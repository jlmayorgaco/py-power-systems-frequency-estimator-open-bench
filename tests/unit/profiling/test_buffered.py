from __future__ import annotations

import tracemalloc

import pytest

from openfreqbench.profiling.buffered import BufferedBatchTimer


def test_batch_timer_records_and_summarizes_completed_batches() -> None:
    timer = BufferedBatchTimer(2)
    assert timer.count == 0
    timer.start_batch()
    with pytest.raises(RuntimeError, match="already active"):
        timer.start_batch()
    timer.stop_batch()
    timer.start_batch()
    timer.stop_batch()
    assert timer.count == 2
    assert len(timer.elapsed_ns()) == 2
    assert timer.summary()["count"] == 2
    with pytest.raises(OverflowError, match="full"):
        timer.start_batch()


def test_batch_timer_validates_state_and_capacity() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        BufferedBatchTimer(0)
    with pytest.raises(ValueError, match="positive integer"):
        BufferedBatchTimer(True)
    timer = BufferedBatchTimer(1)
    with pytest.raises(RuntimeError, match="No batch"):
        timer.stop_batch()
    timer.start_batch()
    with pytest.raises(RuntimeError, match="active"):
        timer.elapsed_ns()
    timer.stop_batch()


def test_repeated_timing_does_not_retain_a_python_object_per_batch() -> None:
    count = 20_000
    timer = BufferedBatchTimer(count)
    tracemalloc.start()
    try:
        for _ in range(100):
            timer.start_batch()
            timer.stop_batch()
        before, _ = tracemalloc.get_traced_memory()
        for _ in range(count - 100):
            timer.start_batch()
            timer.stop_batch()
        after, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # Allow interpreter bookkeeping while guarding against per-batch retained objects.
    assert after - before < 4096
    assert timer.count == count
