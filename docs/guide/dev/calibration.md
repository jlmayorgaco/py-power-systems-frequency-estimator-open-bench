# TTE complexity calibration

This guide describes the local calibration APIs under
`openfreqbench.profiling`. They fit timing data supplied by a study; they do
not run estimators or provide reference performance numbers. See the
[dual-clock guide](clock.md) for frame processing and TTE units.

## Fit measured TTE against input size

The primary model is ordinary least squares:

\[
T(N) = aN + b + \epsilon,
\qquad
a = \frac{\sum_i (N_i-\bar{N})(T_i-\bar{T})}{\sum_i (N_i-\bar{N})^2},
\qquad
b = \bar{T} - a\bar{N}.
\]

The reported coefficient of determination is

\[
R^2 = 1 - \frac{\sum_i(T_i-(aN_i+b))^2}{\sum_i(T_i-\bar{T})^2}.
\]

`fit_complexity(input_size, tte_ns, estimator=..., source=...)` requires
matching one-dimensional vectors, nonnegative finite TTE in nanoseconds,
positive N, and at least two distinct sizes. The `source` argument is
mandatory: use `measured` for observed estimator timings and `synthetic` for
emulated values. The source label is carried into JSON output. The fitted
intercept may be negative; that can occur with a finite-range linear fit and
does not imply negative runtime outside the observed range is meaningful.

Use multiple input sizes spanning the operating range and repeat each size
under the same estimator configuration, worker count, numerical thread limits,
and machine conditions. Do not pool measured and synthetic records. The API
fits the supplied samples as-is and does not discard failures or trim outliers
on the caller's behalf.

## Reading a complexity plot

The helper `plot_complexity_curves` plots caller-supplied TTE against N in
milliseconds. It supports linear and log-log axes, deterministic estimator
ordering, and a legend with slope and R². A schematic trend is shown below;
the lines are illustrative and contain no performance measurements:

```text
TTE (ms)
  │                         ·  observed samples
  │                    ·  ╱   fitted trend
  │               ·  ╱
  │          ·  ╱
  │     ·  ╱
  └────────────────────────── N (samples)
```

The classifier compares constant, N, N log N, and N² candidate curves. It
returns `undetermined` when the fit quality or separation between candidate
models is weak. These classes are finite-range heuristics, not proofs of
asymptotic complexity. In particular, a high linear R² over a narrow N range
cannot establish O(N) behavior. Cross-validation provides fold-level R²
variation and a warning when validation fit falls far below the full-data fit.

## Notebook and report APIs

`fit_complexity_table(data, group_by, ...)` accepts pandas DataFrames and
Polars DataFrames when Polars is installed. Include a `source` column or pass
the source explicitly. A group containing both provenance values is rejected.
The output stays in the input dataframe engine.

`build_complexity_section(profiles, source=...)` prepares per-estimator fit
metadata, heuristic classes, and a plot. `append_complexity_section(pdf,
section)` appends the *Algorithmic Complexity* table page and plot page to a
Matplotlib `PdfPages` report. The report includes the source label, and marks
synthetic profiles as not measured execution time.

## Synthetic runtime emulation

`apply_runtime_profile` and `simulate_with_profile` accept only a profile whose
source is `measured`. They scale the measured fit to form synthetic TTE values;
these values are clearly tagged `synthetic` in the returned data and the run
manifest. Emulation uses virtual processing time and does not sleep by default.
It cannot be used to claim measured estimator speed. A separate run-report
integration can call `simulate_with_profile(..., run_json=...)` to persist the
profile source, factor, per-frame estimates, and dual-clock metadata.

## Comparing a run with a reference

The regression checker compares per-method mean measured `wall_ms` values from
`ofb-tte-v1` summaries. It reports the baseline, current value, relative change,
and methods beyond the default 10% threshold. It fails closed when measurements
are missing, below clock resolution, or the method sets differ. No reference
summary is bundled: provide a file produced on the intended reference runner.

```powershell
.venv-ofb/Scripts/python.exe scripts/calibrate_complexity.py compare `
  --baseline benchmarks/golden_tte.json `
  --current artifacts/tte_summary.json --threshold 0.10
```

Template of the measured summary shape (the `null` is a placeholder and must
be replaced with a numeric mean from a measured run before the checker accepts
the file):

```json
{
  "schema": "ofb-tte-v1",
  "unit": "one method on one full realization",
  "methods": {
    "<estimator-id>": {
      "wall_ms": {"status": "measured", "mean": null}
    }
  }
}
```

## Machine normalization limits

`normalize_tte_ns` requires the source and reference profiles to contain the
same explicitly measured `cpu_clock_mhz` or `specint_score`. It applies

\[
T_{ref} = T_{source}\,\frac{S_{source}}{S_{ref}},
\]

where S is the selected machine-speed value. This is a coarse correction. CPU
clock assumes runtime scales inversely with clock and ignores architecture,
memory bandwidth, thermal throttling, compiler, vector instructions, BLAS
threading, and system load. A SPECint-style score is more representative only
when measured with compatible versions and settings. The helper never guesses
clock or benchmark scores from CPU model names. Its output is labelled a
normalized estimate, not observed timing.


## Run a local frame measurement

```sh
python scripts/measure_frame_complexity.py --output artifacts/scaling --repetitions 15
```

The script warms up each control, alternates their order and times `update`
with a monotonic clock. Both controls see the same 60 Hz tone at 2400 Hz.
Nine window sizes run in a seeded order. `calibration.json` contains the
raw samples, medians, source information, machine record, fit and validation
scores. `methods.md` lists theoretical costs. Install `.[tables]` for the typed `summary.parquet` export. Each row records the fitted coefficients, heuristic class and confidence diagnostics for one method. `report.pdf` and `timing.png`
show measured medians and fitted curves. A low held-out R² is evidence
against extrapolating this linear model. Run on an idle host and preserve
the machine record when comparing results.


## Compare the same workload on one host

The CI job extracts the source from commit `8682f6d` and remeasures that
revision on the candidate runner. Four paired repetitions alternate order,
each with the same 12 realization seeds and a single Python worker.
The test requires matching plans and methods, and reports a failure if a
mean wall time increases by more than 10%. Review the per-method times and
rerun under comparable load before attributing a difference to code.

The local Windows comparison of `522eb03` against `8682f6d` observed
389.42 vs 402.86 ms per realization for EKF (baseline then candidate,
+3.45%) and 23.52 vs 23.33 ms for zero crossing (−0.80%). This experiment
compares two versions of the Python implementation on identical inputs.
Keep it separate from Python versus native speed measurements.

## Compare CI runner machines

On each Ubuntu Python 3.12 runner, install the package with `python -m pip
install -e .`, set `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`, and
`MKL_NUM_THREADS=1`, then run:

```sh
python scripts/machine_trial.py measure --output machine.json
```

The fixed workload is `examples/paired_ibr.yaml`, Python engine, one worker,
master seed 42, and its 24-seed schedule. Per-method observations time one full
estimator call and omit scoring and file output. The record includes the suite
SHA-256, seeds, counts, and non-identifying CPU/RAM fields. CPU clock is stored
only when explicitly read from Linux `/proc/cpuinfo` or psutil; it is not
inferred from the CPU model.

Compare runner artifacts with:

```sh
python scripts/machine_trial.py compare --source runner-a.json --reference runner-b.json --output comparison.json
```

The script normalizes each source mean by the explicitly measured CPU clock
using `normalize_tte_ns`, then reports per-method pass/fail for a ±10% deviation
from the reference mean. Missing clock data yields `inconclusive`; incompatible
workloads and malformed observations are errors. Clock-only normalization is
coarse and does not adjust for architecture, turbo behavior, thermal state, or
system load, so the result is an observation rather than a portability claim.

The `measure` command also records 24 independent stationary 60 Hz noisy
signals, with the same sampling rate, duration, Python estimators and worker
count as the IBR trial. Calibration uses a disjoint seed schedule. The order
of calibration and IBR, and of the two methods, alternates per realization.
Every duration is retained. The per-method throughput is the total number of
calibration samples divided by the total calibration execution time; IBR times
never enter that rate. The rate is specific to this workload and implementation.

`compare` retains the original MHz results in `methods` and adds
`calibration.methods` and `calibration.status` for the independent throughput
correction. The latter is `pass` only when both methods meet ±10%, `fail` when
any fails, and `inconclusive` when calibration is absent and no method fails.
Older records remain readable and have inconclusive calibration results.
Mismatched calibration descriptions or invalid observations are rejected.
The throughput index is measured in samples/s. Compare records only for
matching code and execution settings.
