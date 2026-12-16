# Buffered batch profiling

`openfreqbench.profiling.buffered.BufferedBatchTimer` measures elapsed wall time around batches of estimator updates and stores one duration per batch in a fixed-size `numpy.uint64` array. Call `start_batch()` immediately before processing a batch and `stop_batch()` immediately after it. Retrieve copies or compute summaries after the hot loop. Capacity is fixed at construction; overrun and invalid start/stop sequences raise errors.

```python
from openfreqbench.profiling.buffered import BufferedBatchTimer

timer = BufferedBatchTimer(capacity=100)
for batch in batches:
    timer.start_batch()
    for voltage in batch:
        estimator.update(voltage)
    timer.stop_batch()
print(timer.summary())  # Keep aggregation outside the measured loop.
```

This measures processing time for a window (batch) of real frames, with two monotonic clock reads per window. It does not add a timing call or retained Python record per frame. The timer still creates transient Python integers during clock reads and assignment, and the estimator may allocate its own outputs. The API therefore does not claim zero Python allocations.

## Local overhead measurement

The hosted comparison on [the relaunch branch](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49691933895) used 11 repetitions and observed 0.247% overhead. Timing variation is machine-dependent.

Run the standalone measurement from the repository root:

```powershell
.\.venv-ofb\Scripts\python.exe scripts/measure_profile_overhead.py
```

It compares the same 200,000-sample clean 60 Hz, 10 kHz input processed by `RDFTEstimator` with and without timing, in 1,000-sample batches. It prints median total runtime, p50/p95 batch time, and measured overhead against the 3% target. Runtime load can affect this local measurement; rerun under representative quiet conditions and use the emitted `budget_met` field. This value is evidence for that run only, not a test assertion or a general performance guarantee.

Local run (7 repetitions): baseline median 311,087,900 ns, instrumented median 309,203,000 ns, measured overhead −0.61%; batch p50 1,463,850 ns and p95 1,814,715 ns. The run was below 3%. The negative difference is timing noise/variation, not a speedup claim.

The contract test checks buffer capacity, state errors, stored timing count, and bounded retained Python memory with `tracemalloc`. The retention check does not count transient allocations and is not evidence of allocation-free execution. An absolute guarantee of zero transient Python allocations would require a native instrumentation path and is outside this API.
