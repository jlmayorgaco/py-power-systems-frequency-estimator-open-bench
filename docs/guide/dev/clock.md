# Local dual clock and compute model

The clock simulator is a deterministic local harness for studies that need to
separate reference time (`T_sim`) from processing time (`T_proc`). Input frame
timestamps are reference timestamps in seconds; the simulator converts them to
integer nanoseconds. `measured_tte_ns` is the elapsed estimator execution time
in nanoseconds. It is never interpreted as a reference timestamp.

`PMU_Input` and `PMU_Output` are frozen, JSON-ready records. Samples are stored
as finite tuples, and `t_delivery` is an optional delivery time in seconds.
Frames are eligible only after delivery and when the processing clock has
caught up to the reference clock. Frames wait in FIFO order. If `max_queue` is
full, the newly arriving frame is dropped and a `RuntimeWarning` is emitted.

The optional `ComputeModel` adds virtual costs in this order: measured TTE,
fixed deadtime, seeded normal or uniform jitter, clipping at zero, throttling,
then optional sleep cost. All model durations use integer nanoseconds. The
model is disabled in `ClockSimulationConfig` by default. `fast_mode=True` also
prevents sleep cost; actual sleeping requires `fast_mode=False` and an explicit
`real_sleep=True` at the call site. Jitter uses a local NumPy generator, so it
does not change global random state.

Warm-up frames still affect clocks and queue state. They are omitted only from
`reported_rows`, and the exclusion count is included in result metadata. The
result summary reports measured and effective TTE mean and p95. The
`compute_backlog_metrics` helper provides deadline misses, queue length,
queuing delay, utilization, and a validity mask; missing values use NaN with
`valid=False`. `queue_length_histogram` uses integer-centered bins and excludes
the `-1` unknown sentinel from its counts.

This simulator models one local FIFO processing lane and is intended for
repeatable studies. It does not model operating-system scheduling, multiple
workers, network transport, or a hardware acquisition clock.

## Compute model overhead

The regression budget is a 5% median runtime increase with the modeled path
enabled. `scripts/benchmark_compute_model.py` measures the complete dual-clock
loop with and without the model, alternating baseline and modeled runs at least
six times and comparing medians. Its workload computes mean spectral power for
eight channels of 4096 samples on every frame, which represents a modest PMU
feature extraction workload and amortizes per-frame orchestration overhead.
The model uses fixed virtual deadtime and fast mode, so the measurement includes
model bookkeeping without intentionally waiting in real time. The test enforces
the same threshold; if it fails on a runner, the measured regression should be
reported and investigated rather than hidden by changing the samples or test
criterion.

For consecutive equal processing times, the simulation reuses the computed
duration when jitter is disabled and real sleeping is off. It still invokes
the estimator and the measurement callback for each processed frame.
Changes in measured time invalidate the previous duration. Seeded jitter
consumes one draw per processed frame and real delays run on every call.

Reference measurement from the local Windows 11, Python 3.13.9 environment,
320 frames per run and eight alternating repetitions per mode:

| Mode | Median runtime |
| --- | ---: |
| Baseline | 49.383 ms |
| Compute model enabled | 50.500 ms |
| Measured overhead | 2.26% |

These values are an observed reference run, not a portable performance
guarantee. The benchmark script prints all paired samples and the calculated
overhead so each runner can retain its own result.
