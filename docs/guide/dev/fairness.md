# Resource budgets

Declare limits before seeing results. This check reports whether each observation fits the stated resource envelope. It makes no accuracy, PMU certification or standards claim. Compare only summaries from the same inputs, timing conventions and machine conditions.

| Name | Observed value | Default if omitted |
| --- | --- | --- |
| `window_s` | Signal support in seconds | Disabled |
| `latency_ms_p95` | 95th percentile of observed delivery delay in milliseconds | Disabled |
| `rss_peak_mb` | Peak process resident memory in decimal megabytes | Disabled |

An observation passes when every enabled value is finite, nonnegative and less than or equal to its limit. An explicit zero is binding. NaN, infinity, nonnumeric and absent fields fail by default. A metric listed in `ignore_missing` may be absent. A row with no evaluable metrics cannot pass. A configuration with no limits is rejected by the CLI.

## Worked examples

Run from the repository root. The example contains a 40 ms observation window, a delivery p95 of 10 ms and a process peak of 80 MB. The first budget permits 10 ms. The second permits only 9 ms.

```bash
ofb fairness --suite examples/suites/suite_pass.yaml --check-only
ofb fairness --suite examples/suites/suite_pass.yaml --summary examples/suites/observations.csv --report-compliance
ofb fairness --suite examples/suites/suite_fail.yaml --summary examples/suites/observations.csv --report-compliance
```

The first two commands succeed. The last command exits with code 1 and reports `latency_ms_p95: 10.0 > 9 (ms)`. Syntax or input errors exit with code 2. Check-only validates the suite without running an estimator. It cannot predict whether a measured run will fit its budget.

## Which latency should I supply?

Use delivery minus represented instant per frame. A whole-trace timing from `--profiles` describes the execution of many samples. Dividing it by the sample count does not recover the end-to-end p95 of an instrument.

## Why can a missing measurement fail?

A missing delivery time provides no evidence that the deadline was met. Prefer a documented exclusion, with the same rule for all methods, over replacing missing values with zero.
