# OpenFreqBench

[![CI](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/ci.yml)
[![Wheel tests](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/wheel.yml/badge.svg?branch=main)](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/wheel.yml)
[![Native kernels](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/native-kernels.yml/badge.svg?branch=main)](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/native-kernels.yml)
[![Latest release](https://img.shields.io/github/v/release/jlmayorgaco/py-power-systems-frequency-estimator-open-bench?label=latest%20release)](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases)
[![Documentation build](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/pages.yml/badge.svg?branch=main)](docs/guide/index.md)

[Official repository](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench) · [Issue tracker](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues)

A local benchmark for power-system frequency estimators. Compare methods on the same voltage realizations, inspect the transient and recalculate errors from saved predictions.

[Guía en español](docs/next/USO.md) · [Architecture](docs/next/PLAN.md) · [P03 migration](docs/next/P03-CATALOGO.md) · [Roadmap](docs/next/README.md) · [GitHub milestones](docs/next/GITHUB.md)

[Two-trial PDF and Excel demo](examples/README.md) · [Developer guide](docs/guide/index.md) · [OpenDSS 13-node example](docs/guide/dev/ieee13.md) · [Analysis notebook](docs/notebooks/analysis.ipynb)

## Quickstart with a downloaded wheel

Version 0.2.0 is in preparation. The current source identifies itself as
`0.2.0.dev0`. Check the [GitHub Releases page](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases)
for published releases and use a wheel from a trusted build. The documentation
badge shows the Pages workflow status. Deployment is opt-in, so the badge links
to the [local guide](docs/guide/index.md).

In a new directory outside the checkout, create an environment and install the
downloaded wheel. Replace the wheel path with its actual location and filename.
The example uses the current development wheel name.

```sh
cd "$HOME"
mkdir ofb-quickstart
cd ofb-quickstart
python -m venv .venv
source .venv/bin/activate
python -m pip install "/absolute/path/to/openfreqbench-0.2.0.dev0-py3-none-any.whl"
ofb study run --engine python --runs 2 --workers 1 -o first
ofb study verify first
ofb study report first --window-ms 50 -o first-50ms
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.
Open `first/report/index.html` for the original study and
`first-50ms/index.html` for the 50 ms analysis of the saved predictions. Use
fresh output directories for each run and report.

### Validation limits

The [hybrid estimator](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/92)
did not reach the 5% improvement target at every SNR in
either the [stationary study](docs/next/validation/hybrid_adaptive.md) or the
[ramp study](docs/next/validation/hybrid_ramp.md). The ramp blend also trailed
the best raw individual at 10, 20 and 30 dB on the mixed panel. The
[reproducible diagnostic](docs/next/validation/hybrid_diagnostic.md)
checks the recorded predictions and quantifies the shared errors. The studies
cover synthetic signals and do not establish field performance. The
[resource profile](docs/next/validation/resources_v1.md) measures local software
replay and defines its delivery and memory budgets. It provides no PMU
certification.

## Run a paired study

From the repository root, Docker builds the Python package and C++17 library. The study runs offline on your CPU. Compose mounts `examples/` read-only and writes results into `artifacts/`.

```sh
docker compose build ofb
docker compose run --rm ofb study plan
docker compose run --rm ofb study run --runs 32 --workers 4 -o artifacts/first
docker compose run --rm ofb study verify artifacts/first
docker compose run --rm ofb study report artifacts/first --window-ms 50 -o artifacts/first-50ms
```

Open `artifacts/first/report/index.html`. The last command reuses **every saved prediction** and writes an independent analysis to `artifacts/first-50ms/index.html`. Use a fresh output directory for each invocation. On Linux hosts with bind-mount permission issues, create `artifacts` as your user and pass `--user "$(id -u):$(id -g)"` after `--rm`.

## Verify a signed release

Download the assets into `dist/` from the exact release you are verifying.
Use an up-to-date Git checkout with the matching annotated tag. These commands
are for the signed release workflow. Development builds are unsigned.
Use [Gitsign](https://github.com/sigstore/gitsign) and
[Cosign](https://docs.sigstore.dev/cosign/verifying/verify/) to check both
the signer identity and issuer before installing.

```sh
tag=v0.2.0
issuer=https://token.actions.githubusercontent.com
workflow=https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/.github/workflows
gitsign verify-tag "$tag" --certificate-identity "$workflow/sign-tag.yml@refs/heads/main" --certificate-oidc-issuer "$issuer"
cosign verify-blob --bundle dist/SHA256SUMS.sigstore.json --certificate-identity "$workflow/draft.yml@refs/heads/main" --certificate-oidc-issuer "$issuer" dist/SHA256SUMS
sha256sum --check --strict dist/SHA256SUMS
```

Stop if any command fails. Match `git rev-parse "$tag^{commit}"` with
`git_sha` in `dist/release-artifacts.json`. Both distributions embed that
commit in `openfreqbench/_build_provenance.json`. See the
[maintainer runbook](docs/guide/dev/release.md) for the approval steps.

## Install locally

Use Python 3.10+ in a virtual environment. The default example needs no compiler or cloud account.

```sh
python -m pip install -e .
ofb doctor
ofb study init my-study.yaml
ofb study plan my-study.yaml
ofb study run my-study.yaml --engine python -o artifacts/python
```

The [researcher guide](docs/guide/index.md) includes executable examples for estimators and scenarios. For local development, install `python -m pip install -r docs/requirements.txt` and run `python -m mkdocs serve`. Pass `--profiles` to `ofb study run` for the [execution timing and machine profile](docs/guide/dev/profiling.md). See the [reproduction checklist](docs/guide/dev/repro.md) before sharing results.

### Export a study for review

Run these commands from a checkout after creating `artifacts/python`. The export uses saved traces and does not rerun the estimators. Each destination must be new.

```bash
ofb study bundle artifacts/python -o artifacts/private
ofb study verify-bundle artifacts/private
ofb study export artifacts/private --ieee --width-mm 180 -o artifacts/manuscript
```

Open `artifacts/manuscript/index.html` offline. The first figure compares both methods and their signed errors on the first seed. The next displays signed error percentiles for the first configured method and paired RMSE differences in the middle evaluation window. Positive differences mean the first method had higher RMSE. Invalid pairs stay excluded. The `ieee` directory includes a multi-page PDF, vector SVGs, LaTeX tables and the unrounded observations in `sources.json`.

The private bundle copies the synthetic study plan, trace files and verification manifest. Keep the original manifest digest separately when transferring files. A checksum detects changes against a trusted reference. It cannot authenticate the person who produced a run. Never include private recordings or credentials in the study configuration.

### Compare candidate methods and resource limits

```bash
ofb pilot plan
ofb pilot run -o artifacts/pilot.json
ofb pilot run --exploratory -o artifacts/exploratory.json
ofb pilot report artifacts/pilot.json artifacts/exploratory.json -o artifacts/pilot-review
ofb fairness --suite examples/suites/suite_pass.yaml --check-only
ofb fairness --suite examples/suites/suite_pass.yaml --summary examples/suites/observations.csv --report-compliance
```

The [pilot recipe](docs/next/pilot.md) identifies 13 eligible method and signal family combinations out of 48. Exploratory mode measures all 48 while retaining the original exclusions. Repeated seeds may generate identical deterministic inputs. Report distinct input hashes before estimating uncertainty. The [resource checks](docs/guide/dev/fairness.md) use measured summaries. Replace `suite_pass.yaml` with `suite_fail.yaml` to reproduce a missed delivery budget.

### Native execution

To enable native CPU execution locally, compile once using `python scripts/build_native.py --compiler g++`. Set `OFB_NATIVE_LIBRARY` to the resulting absolute path or pass `--library` to `study plan` and `study run`. Supported build commands for other compilers are in the [native guide](docs/next/MOTOR.md). Use trusted local binaries only. A recipe cannot choose an executable library.

```sh
ofb study run my-study.yaml --library build/native/ofb_kernels.so --workers 4 -o artifacts/native
```

## What is measured

The [v1 study](examples/paired_ibr.yaml) compares `ZeroCrossing` and `EKF_Freq` at 60 Hz using `IBR_Fault_v1`. A phase jump, voltage sag and decaying DC offset accompany a ramp or a step. Seeds vary measurement noise. The two estimators receive the same input. The reference is held by the evaluator.

- Each trial reports RMSE, peak error and coverage during the first cycle, first 100 ms and 150–500 ms after the fault. Windows require complete valid coverage. A missing result remains missing.
- A paired difference is EKF RMSE minus zero-crossing RMSE for the same seed and window. The plots show empirical dispersion. The report also gives a paired bootstrap interval for the mean difference.
- The default three trials demonstrate the workflow. They cannot establish a general ranking. Control the scenario, tuning policy and evaluation window before making a scientific claim. This software does not certify PMU compliance.

| Saved output | Purpose |
|---|---|
| `evidence/plan.lock.json` | Resolved settings, seeds, exact methods and protocol |
| `evidence/manifest.json` and `manifest.sha256` | Versions, hashes, method identities and window scores |
| `evidence/traces/*.npz` | One record per seed, including input, reference, predictions and validity masks |
| `report/index.html` | Self-contained offline report |
| `report/diagnostic.{png,pdf,svg}` | Waveform, frequency tracking and paired differences |
| `report/windows.csv` and `window_analysis.csv` | Trial-level evidence and summary statistics |
| `report/paired.json` and `analysis.json` | Paired quantiles, bootstrap results, protocol and output hashes |

## Try your own estimator

Replace `estimate(t_s, v_pu)` and the method ID in [my_estimator.py](examples/my_estimator.py). Return a frequency in Hz for each input sample, optionally with a boolean validity mask. Run trusted code locally. The supplied Hilbert example uses future samples and is marked offline.

```sh
python examples/my_estimator.py artifacts/first artifacts/my-predictions artifacts/my-comparison
```

For other languages, use `ofb study inputs artifacts/first -o artifacts/inputs`. Return one CSV per seed with columns `signal_sha256,t_s,frequency_hz,valid`, preserving the original timestamps. Use `ofb study compare artifacts/first --predictions artifacts/my-predictions --method Candidate-v1 -o artifacts/comparison` to calculate paired differences against both stored methods. See the [exchange format](docs/next/USO.md#5-probar-un-algoritmo-propio).

## Existing suites and development

The original suite commands remain available for the wider registry. They use their own configuration and artifact format. Some registered entries are scaffolds. A registered method still requires independent scientific validation.

```sh
ofb list
ofb run examples/quick_smoke.yaml --dry-run
ofb run examples/quick_smoke.yaml --output artifacts/suite --plots
ofb analyze artifacts/suite --metric RMSE_HZ --output artifacts/suite.md
```

For development install `python -m pip install -e ".[dev]"` and run `python -m pytest tests`. Native integration requires the compiled library. [CPU and GPU measurements](docs/next/ACELERACION.md) describe the two-method pilot in memory. Full exports include additional I/O and plotting costs.

[Documentation](docs/index.md) · [Contribution guide](CONTRIBUTING.md) · [Citation metadata](CITATION.cff) · [License file](LICENSE)

OpenFreqBench is licensed under [Apache-2.0](LICENSE). The [package inventory](docs/next/package_provenance.md) identifies the wheel contents and third-party dependencies.


## Research tables

Install `python -m pip install -e ".[tables]"` to enable Excel and Parquet in
the local Python CLI. CSV and a methods appendix are available without extras.

```sh
ofb study tables artifacts/first -o artifacts/first-tables --parquet --xlsx
```

The [format reference](docs/guide/dev/tabular.md) describes the fields,
units and null values. The command verifies existing traces before export.

## Development

Open the repository in VS Code and select **Dev Containers → Reopen in Container**.
The workspace image contains Python, the native compiler and documentation tools.
Use **Run Task** for Lint, Types, Tests, Benchmark or Docs. On POSIX hosts,
run `make dev` and `.venv-ofb/bin/python -m pip install -r docs/requirements.txt`
once. Then use `make lint type test`, `make docs` or
`make bench-smoke OUT=artifacts/my-run` with a fresh output path.
`make clean` removes local test and type caches and preserves research results.


## Bring an algorithm or a signal

Generate a standalone example, edit the estimator and rerun its tests.
The estimator starter uses the FFT control until you replace its kernel.
The scenario starter produces measured voltage and a separate reference.

```sh
ofb scaffold estimator GridTracker --project -o GridTracker
ofb scaffold scenario GridEvent --project -o GridEvent
python -m pytest GridTracker GridEvent
```

The flag-oriented `run_bench` entry point uses the same study parser as `ofb`.
Progress is shown per estimator on an interactive terminal. The `-v` option emits plain completion lines in CI. Use `--print-config` or `--dry-run` to preview, `--check-only` to validate
a study or budget suite, and `--profiles` to record timings. Flags override
`PFB_SEED`, `PFB_OUT`, `PFB_ENGINE`, `PFB_WORKERS` and `PFB_RUNS`, which
override values provided by YAML or defaults. The standard output path is
`artifacts/<experiment_id>`. Choose a new directory per run.
`run_bench` exit codes are 2 for configuration errors, 3 for execution
failures, 4 for I/O failures and 1 for unexpected exceptions. Use `-vv` for
a traceback. `pyopenfreqbench` is an alias for `ofb`.

```sh
run_bench --suite examples/paired_ibr.yaml --seed 42 --print-config
run_bench --suite examples/paired_ibr.yaml --engine python --profiles --out artifacts/paired
```

For Bash, run `source <(ofb completion --shell bash)` in the active shell.
For Zsh, run `autoload -Uz compinit && compinit` then
`source <(ofb completion --shell zsh)`. For Fish, run
`ofb completion --shell fish | source`. Replace `ofb` with `run_bench` to
enable completion for the flag-oriented command.
