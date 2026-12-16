# OpenFreqBench changelog

## Unreleased — 0.2.0.dev0

### Added

- Local paired experiments with common voltage realizations, explicit references and saved predictions for independent rescoring.
- Optional C++17 CPU kernels for the paired IBR workload, including a pure Python fallback and cross-platform parity tests.
- A six-method diagnostic pilot, paired window contrasts, waveform generators, CSV input and standalone starter projects.
- Offline HTML, PDF, SVG, LaTeX, Parquet and Excel exports, with a runnable analysis notebook.
- PMU frame controls, a processing-clock simulator, resource budgets and measured scaling reports.

### Fixed

- Corrected the packaging license to match the existing Apache-2.0 license and preserved upstream notices.
- Separated experimental eligibility from exploratory coverage and kept undefined reference derivatives out of scoring.
- Aligned RLS decimation with the reference configuration and documented transient limitations.

### Changed

- The supported CLI is `ofb`. The `pyopenfreqbench` alias and `run_bench` accept installed-package workflows.
- Existing outputs are preserved by the study workflow. Use a fresh directory for each export.

[Compare the integration branch with the original working tree](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/compare/9ddaff0...codex/openfreqbench-relaunch)
