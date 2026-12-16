# Tabular exports

`openfreqbench.reports.tabular.export_tables` writes tabular artifacts from a verified `DirectoryTraceStore`. It always writes a lightweight `summary.csv`; `parquet=True` additionally writes frame and summary Parquet, and `xlsx=True` writes a workbook. Export routines consume the saved arrays and manifest provenance; they do not rerun estimators or scenarios.

The frame Parquet output has a fixed, versioned Arrow schema. It stores time in seconds, estimated and reference frequency in hertz, estimator and scenario IDs, seed, sample index, sample validity, and the input signal SHA-256. Schema metadata carries the plan hash, experiment ID, units, and code provenance.

The companion `summary.parquet` contains one saved score per trial, method, and evaluation window, including sample counts, coverage fraction, RMSE, and peak error. Schema metadata includes an ISO UTC export time, suite plan hash, units, and provenance. FE, RFE, TVE, measured latency, and fairness flags remain nullable because the current trace store does not preserve those quantities; the exporter does not infer them. Missing scores are Arrow nulls rather than strings or coerced values.

The source trace format does not store RoCoF arrays. `rocof_est` and `rocof_true` therefore remain null; the exporter does not infer derivatives from frequency samples. Missing frequency references likewise remain null. Invalid estimator samples retain their numeric payload and have `valid=false`.

Parquet support is optional and imported only when requested. Install `python -m pip install -e '.[tables]'` from the repository root before calling `export_tables(..., parquet=True)`. XLSX support is likewise optional and loaded only for `export_tables(..., xlsx=True)`; it writes `summary` and `methods` sheets with fixed ordering, frozen headers, numeric alignment, and percentage formats. Exports publish atomically into a new output directory and refuse to overwrite an existing directory.

Every export directory also includes `methods.md`, deterministically rendered from the verified plan and manifest provenance. It records the declared sample rate, estimator variants and parameters, evaluation windows, plan fingerprint, and available machine card or latency metadata. Fields absent from the source stay explicitly unavailable.

The CSV is comma-delimited and sorted by seed, estimator ID, and window. Its `export_time_utc` field is ISO 8601 UTC. Numeric values use a round-trip-safe representation by default; callers can request a bounded `round_digits` value for quick inspection. Missing numeric metrics are blank cells rather than the string `nan`.


## Example

```sh
ofb study run --engine python --runs 2 -o artifacts/small
ofb study tables artifacts/small -o artifacts/basic
ofb study tables artifacts/small -o artifacts/full --parquet --xlsx
```

The basic export writes `summary.csv` and `methods.md`. Full export adds
`frames.parquet`, `summary.parquet` and `report.xlsx`. Compare stable
columns independently of the UTC export time. The Parquet sample file
contains per-sample predictions and references. Treat it as private until
the measurement license allows redistribution.
