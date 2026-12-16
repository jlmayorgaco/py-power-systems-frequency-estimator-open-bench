# Saved-summary diagnostics

`openfreqbench.reports.diagnostics.pareto_accuracy_latency` reads saved summary Parquet and plots measured FE at p95 against mean TTE. It requires estimator, profile, scenario, hardware, and policy identities so incompatible runs are never compared in one Pareto calculation.

Both axes are minimized in their original units: frequency error in hertz and latency in milliseconds. A zero remains zero in the exported table; the plot does not substitute a floor. Missing metric columns, missing values, non-`ok` scores, and duplicate estimator rows within a comparison group are reported as unavailable or excluded with a reason.

The current `DirectoryTraceStore` summary does not store FE-at-p95 or mean TTE. The diagnostic therefore marks those plots unavailable for that source rather than deriving them from RMSE, sample frequency, or estimator configuration.

`deadline_miss_heatmap` reads explicit `snr_db`, `rocof_hz_per_s`, and `deadline_miss_rate` columns. It facets by profile, scenario, estimator, hardware, and policy, fixes the color scale to [0, 1], and excludes missing or duplicate cells with reasons. Log axes are accepted only for strictly positive coordinates. The current trace store does not store these fields, so the heatmap reports them as unavailable until such measurements are present.

`queue_length_histogram` consumes an explicit integer `queue_len` per frame and separates profiles, scenarios, estimators, hardware, and policies. It uses stable bins for 0–64 plus a `>64` overflow bin, reports the total frame denominator, and overlays the measured mean and median. The current `DirectoryTraceStore` has no queue-length field, so the plot reports it unavailable instead of estimating queue state.
