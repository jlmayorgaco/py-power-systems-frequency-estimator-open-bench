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

### Paired reference protocol (issue 287)

The budget remains a **5% increase in elapsed time**. The baseline (A) and
the enabled model (B) consume the same 320 frames drawn with seed 812.
Each frame uses the mean spectral power of eight channels of 4,096 samples.
Warm up both orders, AB then BA, and exclude those four runs. Record 60
pairs alternating AB and BA. Count all processed frames and retain every
timing. Measure elapsed and process CPU time separately. Only elapsed time
decides the outcome. The prior ratio of marginal medians is retained for
comparison on these same observations.

Within each consecutive AB/BA block take the geometric mean of the two
model-to-baseline ratios. Estimate overhead as the median block ratio
minus one. The central distribution-free interval for the median uses
binomial order statistics with at least 95% nominal coverage under
independent, identically distributed blocks. For 30 blocks these are
positions 10 and 21, counted from one. Thermal drift and shared-host
contention can violate independence. This is a diagnostic interval for
one run on one machine.

- A lower bound above 5% fails the budget, including when order matters.
- An upper bound at or below 5% passes only when the two order-specific
  median overheads differ by at most ten percentage points.
- An overlapping interval, too few blocks or excess order sensitivity
  otherwise gives an inconclusive result. Investigate the raw timings
  before collecting another run. Retain the first result.

Use a single BLAS thread. Compare an unpinned Windows workstation with a
single-CPU Linux reference process on a hosted runner. CPU affinity controls
migration but does not guarantee an idle host. Keep performance decisions
out of the generic test suite. Run the real gate once in the Linux reference
job and archive its JSON even if it fails. The command below exits with 0
for pass, 1 for a measured regression and 2 for inconclusive evidence.

```sh
python -m scripts.benchmark_compute_model --frames 320 --repetitions 60 --seed 812 --output clock.json --check
```

For consecutive equal processing times, the simulation reuses the computed
duration when jitter is disabled and real sleeping is off. It still invokes
the estimator and the measurement callback for each processed frame.
Changes in measured time invalidate the previous duration. Seeded jitter
consumes one draw per processed frame and real delays run on every call.

Historical measurement from the local Windows 11, Python 3.13.9 environment,
320 frames per run and eight alternating repetitions per mode:

| Mode | Median runtime |
| --- | ---: |
| Baseline | 49.383 ms |
| Compute model enabled | 50.500 ms |
| Measured overhead | 2.26% |

The historical eight pairs cannot support the new interval. On a shared
Windows 11 workstation (Core Ultra 9 185H), 60 pairs took 9.51 seconds
including warmup. The previous statistic on those pairs was -2.58%.
The block estimate was -6.38% with bounds of -11.66% and +2.13%.
The order gap was 13.00 percentage points, so this run was inconclusive.
Negative measured overhead does not demonstrate a speedup.
The raw Windows timings are in `docs/next/evidencia/clock287/windows.json`. The reference job runs for changes to the
clock, its benchmark, budget tests or declared dependencies. Its JSON
artifact includes every pair, CPU affinity and process CPU times.
