# Result Schema

## Artifact Layout

```
artifacts/
└── <scenario_id>/
    └── <method_id>/
        └── <method_id>_<YYYYMMDD_HHMMSS>_report.json
```

## report.json Schema

```json
{
  "scenario_id": "G1_E1_1_Pure_60Hz",
  "method_id": "ZeroCrossing",
  "seed": 0,
  "schema_version": "v1",
  "metrics": {
    "RMSE_HZ": 0.012,
    "MAE_HZ": 0.010,
    ...
  },
  "aggregated": {
    "RMSE_HZ": {"mean": 0.012, "std": 0.001, "max": 0.015, "p95": 0.014, "n": 100}
  }
}
```

## Smoke benchmark reports (`ofb smoke`)

These are `reports/<scenario>/<estimator>/report.json` and `reports/summary.json`.
When a recipe lists one scenario with different `params` or `mc_perturbations`,
each of those entries uses `<scenario>__<hash>` as its directory name, in `raw/`
and `reports/`. Its report and summary pair add `scenario_entry` (that name),
`scenario_params` and `mc_perturbations`; `scenario_id` is unchanged. These
documents have `schema_version` `"2.3"`, and keep the 2.1 and 2.2 fields
described below where they apply.

In `summary.json`, `scenarios` holds these entry names for repeated scenarios.
Join it with `pairs[].scenario_entry`, falling back to `pairs[].scenario_id`
where that field is absent; a join on `scenario_id` alone will not match.

`ofb run` names directories and checkpoint keys `<scenario>__<hash>` too, from
`params` only, because it does not apply `mc_perturbations`. The names of the
two commands match when the recipe has no perturbations.

A recipe with an empty scenario or estimator list makes `ofb smoke` exit 1
without writing anything.
A document has `schema_version` `"2.0"` when tuning had no failure, and `"2.1"`
when at least one trial failed or a pair has no result. In `summary.json` one
such pair is enough.

Version 2.1 adds these fields, only for the affected pairs:

| `report.json` (`tuning`) | `summary.json` (pair) | Meaning |
| --- | --- | --- |
| `status` | `tune_status` | `ok`, `no_result`, `scenario_failed` or `no_window` |
| `n_failed_trials` | `tune_failed_trials` | candidates that could not be scored |
| `failures` | | parameters, `stage` (`configure`, `run`, `metric`), exception type, message, seed |
| `error` | | why the whole pair was abandoned (`build`, `window` or an empty grid), else null |

Version 2.2 marks a document tuned with `benchmark.selection_policy:
measured-support-v1`. It keeps the 2.1 fields for pairs with a failure and adds:

| `report.json` (`tuning`) | `summary.json` (pair) | Meaning |
| --- | --- | --- |
| `selection_policy` | `tune_selection_policy` | the policy name; absent under `legacy-v1` |
| `best_coverage` | | lowest supported fraction of the selected candidate over the tuning seeds, null without a selected candidate |

Under that policy `stage` can also be `support` (`InsufficientSupportError`) or
`probe` (`UnresponsiveCandidateError`). `best_score_hz` then covers the supported
samples only, so do not compare it with a `legacy-v1` score. See
[the rule and its limits](next/SELECCION314.md).

Version 2.4 marks a document tuned with `benchmark.selection_policy:
measured-support-v2`. It keeps the 2.2 fields and adds `warm_up_samples` to
`tuning` in `report.json`: the warm-up shared by every candidate. It is null when
no record was built: the method has no grid, the scenario failed to build, or
every candidate failed to configure. `no_window` then also means that less than 0.1 s of record was
left after it. The metrics of the runs after tuning still use
`metrics.warm_up_s`. If the recipe also repeats a scenario, the document stays at
2.4 and carries the 2.3 fields too: the version is the highest that applies.
`ofb smoke --dynamic` changes only the console table. See [the bounded-hold rule](next/SELECCION345.md).

A recipe that sets a known estimator `*_policy` to a value other than that
estimator's default adds `estimator_policies` (names and values) to that pair in
both files. Writing the default out adds nothing, and neither does an unknown or
misspelt key. `best_params` lists only the tuned values.

A named policy is not a distinct identity for smoke paths or for resume today.
Smoke documents carry no identity hash, and listing one estimator twice with
different policies writes one report, the last. `ofb run --resume` matches
completed pairs by estimator and scenario names, so it keeps the earlier result
after a policy change.

A candidate that fails on any tuning seed is not selectable. A pair whose status
is not `ok` is not run: `n_runs` is 0, `best_params` and `aggregated` are `{}`,
`per_seed` is `[]`, `best_score_hz` / `tune_score_hz` are null and the summary
statistics are null. `scenario_failed` and `no_window` are not estimator failures.

Exit code: 0 when every pair has a result, 1 when none has, 3 when only some have.

A recipe that names an unregistered scenario or estimator also exits 1, lists
every unknown name with close matches, and runs and writes nothing.
