# Generated artifact reference

The sizes and row counts below were measured from the generated directories in this checkout. They describe the current local artifacts and may change when their inputs or schemas change.

## `artifacts/research-tables/`

The directory contains a verified IBR Fault v1 study with two estimators and 32 saved seeds. Frame rows are ordered by seed, estimator, then sample; summary rows are per seed, estimator, and evaluation window.

| File | Format and contents | Size | Typical use |
|---|---|---:|---|
| `frames.parquet` | Parquet, 1,024,000 rows; `t`, `f_est`, `f_true`, `rocof_est`, `rocof_true`, estimator/scenario IDs, seed, sample index, validity, and signal SHA-256. RoCoF columns are null because the source store does not record them. | 13,045,446 bytes | Sample-level analysis and offline plotting. |
| `summary.parquet` | Parquet, 192 rows; 32 seeds × 2 estimators × 3 windows, counts, coverage, RMSE and peak error. FE, RFE, TVE, measured latency, and fairness are nullable when absent from the source. | 13,938 bytes | Typed programmatic score comparison. |
| `summary.csv` | CSV, 192 rows; human-readable subset of summary columns with round-trip float text and UTC export time. | 52,537 bytes | Quick inspection and spreadsheet import. |
| `report.xlsx` | Workbook with `summary` (192 data rows) and `methods` (2 estimator rows). Headers are frozen and numeric columns formatted. | 26,020 bytes | Manual review and presentation. |
| `methods.md` | Markdown appendix with plan hash, sample rate, windows, method configurations, and fields unavailable in provenance. | 907 bytes | Reproduction notes and methods appendix. |

## `artifacts/reproduction-190545-report/`

This generated report reads the saved study artifacts listed in `ieee/sources.json`. It covers 32 seeds, two estimators, and the IBR Fault v1 scenario at 10 kHz. The figures below are embedded previews of the SVG files present in the output directory.

| File | Format and contents | Size | Typical use |
|---|---|---:|---|
| `index.html` | Standalone HTML report with configuration, source identities, scores, and figure links. | 572,668 bytes | Interactive local review. |
| `ieee/figure-01.svg` | Vector figure with frequency tracking, reference, valid-sample gaps, and signed error panel. | 158,290 bytes | Inspect estimator trajectories and errors. |
| `ieee/figure-02.svg` | Vector figure with temporal error distribution and paired RMSE differences over the 32 saved seeds. | 883,315 bytes | Inspect per-time error support and paired score differences. |
| `ieee/report.pdf` | Eight-page PDF export. | 361,588 bytes | Print or attach to a report. |
| `ieee/scores.tex` | LaTeX score table. | 13,122 bytes | Include the saved window results in a paper. |
| `ieee/sources.json` | Input plan fingerprint, seed schedule, configuration, and result provenance. | 42,212 bytes | Audit what the report used. |

### Figure 1: frequency tracking and signed error

![Frequency tracking and signed-error preview from the generated SVG](../assets/figure-01.svg)

The figure plots the reference and both estimators on the same time axis. Invalid estimate samples appear as gaps; the error trace is limited to samples valid for both estimate and reference.

### Figure 2: temporal error distribution and paired RMSE

![Temporal error distribution and paired-RMSE preview from the generated SVG](../assets/figure-02.svg)

The top panel shows the valid-run error band and median for ZeroCrossing. The lower panel shows paired ZeroCrossing-minus-EKF_Freq RMSE differences for the 100 ms window, with the number of valid pairs shown in the panel.
