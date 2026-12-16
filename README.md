<h1 align="center">
  <img src="docs/assets/openfreqbench_logo.png" alt="OpenFreqBench" width="220">
</h1>

<p align="center">
  <strong>Compare power-system frequency estimators on the same voltage waveform.</strong><br>
  Run paired Monte Carlo trials locally, inspect fault transients and rescore saved predictions.
</p>

<p align="center">
  <a href="https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/ci.yml"><img alt="Continuous integration" src="https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="pyproject.toml"><img alt="Python 3.10 through 3.13" src="https://img.shields.io/badge/Python-3.10%E2%80%933.13-245780"></a>
  <a href="docs/next/MOTOR.md"><img alt="Optional C++17 engine" src="https://img.shields.io/badge/C%2B%2B17-optional-245780"></a>
  <a href="LICENSE"><img alt="Apache 2.0 license" src="https://img.shields.io/badge/License-Apache%202.0-227357"></a>
</p>

<p align="center">
  <a href="#getting-started">Getting started</a> ·
  <a href="#test-your-own-estimator">Your estimator</a> ·
  <a href="docs/guide/index.md">Documentation</a> ·
  <a href="docs/next/USO.md">Guía en español</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="#citation">Citation</a>
</p>

<picture>
  <source media="(max-width: 680px)" srcset="docs/assets/paired-study-compact.svg">
  <img src="docs/assets/paired-study.svg" alt="A voltage sag and phase jump at 0 ms cause both frequency estimates to spike. The EKF has lower mean RMSE in the first cycle and first 100 ms. Zero crossing has lower error from 150 to 500 ms." width="100%">
</picture>

**Which estimator tracks the fault better?** In this example, the extended Kalman filter (EKF) had lower root mean square error (RMSE) over the first 100 ms. Zero crossing had lower error from 150 to 500 ms. The plot shows one trial, and the table averages two. [Explore a 32-trial study](docs/guide/dev/artifact-reference.md).

## Getting started

Use **Python 3.10–3.13** and Git on Windows, macOS or Linux. The first run needs only a CPU. The current development version is `0.2.0.dev0`.

### 1. Install from source

```sh
git clone https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench.git openfreqbench
cd openfreqbench
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell. Then install the package.

```sh
python -m pip install -e .
```

<details>
<summary>Other installation options</summary>

- [Run with Docker Compose](docs/cli-recipes.md#docker-compose) to use the bundled C++17 CPU engine.
- [Install a downloaded wheel](docs/cli-recipes.md#quickstart-with-a-downloaded-wheel) in an empty directory.
- [Build the native library](docs/next/MOTOR.md) for local Python experiments.

</details>

### 2. Run and verify a comparison

```sh
ofb study run --engine python --runs 2 --workers 1 -o artifacts/first
ofb study verify artifacts/first
```

Open **`artifacts/first/report/index.html`** in your browser. The [default experiment](examples/paired_ibr.yaml) samples a 60 Hz signal at 10 kHz. At 0.5 s, the voltage drops to 0.75 pu and the frequency starts a −2 Hz/s ramp. Each estimator sees the same samples for each seed. Only the evaluator sees the reference frequency.

Expect **12 scores** across two trials, two methods and three time windows. Use a fresh output directory for each run.

### 3. Change the window without rerunning the estimators

```sh
ofb study report artifacts/first --window-ms 50 -o artifacts/first-50ms
```

Open `artifacts/first-50ms/index.html`. Compare the new 50 ms results with the original 100 ms results. The predictions stay fixed, so the difference comes from the evaluation window.

## Test your own estimator

Start with [`examples/my_estimator.py`](examples/my_estimator.py). Replace `estimate(t_s, v_pu)` and give your method a unique ID. Return one frequency in hertz per sample and, optionally, a boolean validity mask. The supplied Hilbert example uses future samples and is intended for offline analysis.

```sh
python examples/my_estimator.py artifacts/first artifacts/predictions artifacts/comparison
```

The comparison uses both baselines from the first study. For a streaming estimator, implement [`reset` and `update`](docs/guide/dev/estimators.md). For MATLAB, Julia, Rust or another language, use the [CSV exchange format](docs/next/USO.md#5-probar-un-algoritmo-propio).

## From an experiment to a paper

| Research task | Start here |
| --- | --- |
| Change the fault, sample rate or seed | [Study configuration](docs/guide/getting-started.md) · [Scenario interface](docs/guide/dev/scenarios.md) |
| Examine traces, coverage and paired errors | [How to read the report](docs/guide/reports.md) · [Output files](docs/cli-recipes.md#what-is-measured) |
| Export figures, tables and reproducible results | [PDF and Excel example](examples/README.md) · [Review bundle](docs/cli-recipes.md#export-a-study-for-review) · [Analysis notebook](docs/notebooks/analysis.ipynb) |
| Measure computational cost | [Profiling](docs/guide/dev/profiling.md) · [Resource budgets](docs/guide/dev/fairness.md) · [CPU and GPU measurements](docs/next/ACELERACION.md) |
| Explore other methods and signals | [Six-method pilot](docs/next/pilot.md) · [OpenDSS 13-node case](docs/guide/dev/ieee13.md) · [P03 catalog](docs/next/P03-CATALOGO.md) |

### Interpreting the evidence

Two trials illustrate the workflow. A general ranking requires independent signals, an explicit tuning policy and a prespecified scoring protocol. The software evaluates algorithms on defined inputs. It does not certify physical phasor measurement units (PMUs).

The [phase fusion experiment](docs/next/validation/hybrid_phase.md) reduced mean absolute frequency error by 15–25% against the best original individual control on 1,728 synthetic records. It uses up to one second of history and reports a frame 249.95 ms old. Gains over individual history controls were 8–13% after rounding. The [earlier frequency blends](docs/next/validation/hybrid_diagnostic.md) missed their target. See [validation limits](docs/next/VALIDACION.md) and the [reproduction checklist](docs/guide/dev/repro.md).

## Contributing

[Report a bug or propose a method](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/new/choose). Include a small reproducible example, expected behavior and the signal parameters. For code changes, start with the [contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md).

[Architecture](docs/next/PLAN.md) · [CLI recipes](docs/cli-recipes.md) · [Roadmap](docs/next/GITHUB.md) · [Changelog](CHANGELOG.md)

## Citation

Use [`CITATION.cff`](CITATION.cff) to cite OpenFreqBench. Record the exact commit, study configuration and seed schedule with your results. Keep the manifest digest separately so a reviewer can verify the files.

## License

[Apache License 2.0](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

<details>
<summary>Verify a signed release</summary>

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

</details>
