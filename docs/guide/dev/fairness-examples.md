# Resource budget examples

These worked examples use the repository's `ofb fairness` command, suite files, and recorded summary. They illustrate inclusive resource limits; they are not benchmark measurements or a performance comparison.

## Budget fields

| Budget field | Unit | Default when omitted | Comparison |
| --- | --- | --- | --- |
| `window_s` | seconds (`s`) | Disabled | Measured signal support window ≤ limit |
| `latency_ms_p95` | milliseconds (`ms`) | Disabled | p95 delivery latency ≤ limit |
| `rss_peak_mb` | decimal megabytes (`MB`) | Disabled | Peak process RSS ≤ limit |

The model's field values are `0` when omitted, but omission disables that budget. Setting a field explicitly to `0` enables a binding zero limit. A fairness evaluation requires at least one explicitly supplied budget. Negative or non-finite observations fail. Missing or nonnumeric observations fail unless their field is named by `ignore_missing`; a row with no evaluable active budgets still cannot pass. Each observation must meet every enabled limit. The threshold is inclusive (`value <= limit`).

## Passing example

The checked-in observation is `window_s=0.04 s`, `latency_ms_p95=10 ms`, and `rss_peak_mb=80 MB`. Its suite sets limits of `0.04 s`, `10 ms`, and `100 MB`, so equality at the window and latency thresholds passes.

Command:

```console
ofb fairness --suite examples/suites/suite_pass.yaml --summary examples/suites/observations.csv --report-compliance
```

![Captured terminal transcript for the passing fairness example](fairness-pass.svg)

## Failing example

The same observation is evaluated against a `9 ms` p95 latency limit. Its observed `10 ms` is over the limit, so the command exits with status 1 and reports the failing field and unit.

Command:

```console
ofb fairness --suite examples/suites/suite_fail.yaml --summary examples/suites/observations.csv --report-compliance
```

![Captured terminal transcript for the failing fairness example](fairness-fail.svg)

The SVG images are Rich exports of transcripts from actual local invocations of `ofb fairness`. They render the captured command output in a terminal style; they are not screenshots of a physical display. The output includes a suite digest so the exact budget configuration is visible.

## Interpretation notes

- `window_s` describes the measured signal support window. It is not a wall-clock runtime limit.
- `latency_ms_p95` is the 95th percentile of delivery delay measured against the represented instant, per reported frame. Whole-trace profiling divided by sample count is not a substitute.
- `rss_peak_mb` is process peak resident memory converted from bytes using decimal megabytes.
- If a reported frame lacks delivery or estimator timing, the summary leaves latency unevaluable. Missing data does not imply that a deadline was met.
- Budgets do not assert estimator accuracy, PMU certification, or conformance to an external standard. Compare runs only under compatible inputs, timing rules, and machine conditions.

## FAQ

**Does a default zero mean no resources are allowed?** No. A budget is disabled when omitted; explicit zero is a real threshold.

**Can I ignore a missing metric?** Yes, declare the metric in `ignore_missing`. Apply that policy consistently to all estimators being compared and retain the missingness in the report.

**Does `--check-only` prove a run will pass?** No. It validates the suite and its declared limits without executing an estimator or checking measurements.

**What does a failure mean?** At least one supplied observation exceeded a declared limit, was invalid, or lacked a required measurement. It is a resource-envelope result only.
