# Machine profile and execution time

Pass `--profiles` to `ofb study run` to add `run.json` and `tte_summary.json` at the study root. The default leaves profiling off. The runner measures one method on one complete realization after startup and before scoring. It never samples a clock inside a scalar update. The recorded duration covers the call and output handling, including native buffer allocation where applicable.

| Field | Type | Units | Interpretation |
| --- | --- | --- | --- |
| schema, version | string | identifier | Run metadata schema and installed package |
| suite_sha256, code_sha256 | string | hex | Frozen plan and evaluated implementation |
| git.sha, git.dirty | string and boolean | revision | Null Git object outside the source checkout |
| seeds | object | integers | Project master and NumPy schedule seed. An unused or undeclared RNG is null. |
| realization_seeds | array | integers | Ordered noise realizations |
| engine, workers | string and integer | count | Configured backend and concurrency |
| machine.os, kernel, python, numpy | strings | versions | Execution environment |
| machine.cpu | object | model and counts | Logical and physical CPU counts, possibly unavailable |
| machine.ram_bytes | integer | bytes | Total physical memory |
| machine.blas | object | provider and counts | Loaded providers, runtime pool sizes and selected environment limits |
| machine.timestamp_utc, timezone | strings | time | UTC sample time and local zone |
| rss_bytes, peak_rss_bytes | integers | bytes | Current process resident memory and OS peak if available |
| obj_peak_bytes | integer | bytes | Optional SDK estimate for tracked objects. Not a process measurement. |
| methods.*.count | integer | realizations | Number of timed estimator blocks |
| methods.*.wall_ms | object | ms | Elapsed duration per block |
| methods.*.process_cpu_ms | object | ms | Process CPU during the block. Concurrent calls can overlap. |
| status, unresolved_count | string and integer | blocks | Unresolved clock differences suppress that distribution |
| mean, p50, p90, p95, p99, max | numbers or null | ms | Summary for a measured timer |

An illustrative extract from `run.json` uses the default seed schedule.

```json
{"schema":"ofb-run-v1","engine":"python","workers":1,"seeds":{"project":42,"numpy":42,"random":null}}
```

A CPU reading below clock resolution is not evidence of no work. Use longer traces or separate profiling repetitions. Report uncertainty, trial count, warm-up and worker configuration when comparing teams. A wall-clock duration is distinct from the represented instant, availability and delivery delay.

The v1 contract accepts additional fields. Removing a required field or changing its meaning requires a new schema version. See the [reproducibility checklist](repro.md).
