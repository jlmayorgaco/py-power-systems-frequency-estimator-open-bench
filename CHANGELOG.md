# OpenFreqBench changelog

## [0.5.0] - Unreleased

### Added

- Compare [nominal and pre-event controls](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/CONTROLES-05.md) and secondary paired effects on saved predictions. The primary research-v1 comparisons retain their original sample support.
- Check a local estimator with `ofb check-method`, inspect integrity, execution and eligibility with `ofb verify-benchmark --json`, and replay saved P03 predictions with `ofb panel verify-candidate`.
- Reproduce the [paired Kalman study](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/CALIBRACION212.md) with separate calibration and validation draws, offline plots and tables. The study retains the UKF trials that lost tracking and records differences between numerical environments.
- Select `adaptation_policy: normalized-v1` in SOGI_FLL and DSOGI_FLL for a gain-normalised adaptation without the equilibrium bias. The slow legacy default remains. See the [derivation, holdout and failure cases](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/FLL292.md).
- Try [Type3_SOGI_PLL_v1](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/TIPO3-228.md) through the experimental registry. This option remains separate from the published estimator defaults.
- Inspect near-limit crossing behavior and missing coverage in a [registered 60-block study](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/RESULTADOS260.md).
- Measure clock drift, sampling jitter, clipping, ADC resolution and lost samples on [matched dynamic signals](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/ADQUISICION282.md) at 50 and 60 Hz. The magnitudes are provisional and the study is synthetic.
- Compare the same estimator on phase a and after a shared [causal positive-sequence front end](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/SECUENCIA226.md), on three-phase records defined by sequence phasors. The scalar contrast also adds two channels. With matched channels the front end gained at most 0.26 mHz from 200 to 300 ms into a fault at constant frequency, and cost 3.4 to 5.0 mHz there on a ramp. From 20 to 200 ms after a balanced sag with a phase jump cleared, it raised the ramp RMSE by 31.8 mHz at 50 Hz and 49.8 mHz at 60 Hz. No registered method accepts three channels. The study is synthetic and awaits an independent power-engineering review.
- Select the Hann two-point correction for `IpDFT` with `interpolation_policy: hann-v1`. The default `legacy-v1` keeps the published outputs, which read 62.32 Hz on a clean 60 Hz tone. See the [bias derivation and limits](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/IPDFT291.md).
- Withdraw samples without an in-band estimate in IpDFT, FFTPeak, RDFT and WLS with `validity_policy: in-band-v1`. Frequencies do not change and the default `legacy-v1` keeps the published masks. See [coverage, error and limits](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/VALIDEZ304.md).
- Read why a [minimum explained-energy and window-refill rule](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/ENERGIA312.md) for the validity of IpDFT, FFTPeak, RDFT and WLS was not adopted. The first registered calibration found no threshold. The second selected 0.2 and failed its confirmation: 14 to 42 % of low-pass noise stayed valid, against a limit of 1 %. No validity policy, mask or frequency changes.
- Read the training provenance of each learned estimator in `ofb models`, with coded reasons when a model cannot support accuracy claims. No learned estimator is accuracy-qualified yet. Only `ofb models` applies this gate: matrix and publication runs and direct registry use bypass it. The manifest schema is now `ofb-model-audit-v2`, and a model that raises is recorded under `failures` without stopping the report. See the [record, gate and open decisions](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/PROCEDENCIA281.md).
- Reject tuning candidates in `ofb smoke` that ignore the input or report too few measurements, with `benchmark.selection_policy: measured-support-v1`. It scores supported samples and requires 95 % coverage after warm-up. Weak responses and frozen estimates can still win on a constant tone. Reports then use [schema 2.2](docs/result_schema.md). The default `legacy-v1` keeps the previous selection. Windows much longer than the warm-up are also rejected. See [the rule, results and limits](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/SELECCION314.md).
- Start every tuning candidate after the longest window of its grid, and limit how long a held value counts, with `benchmark.selection_policy: measured-support-v2` in `ofb smoke`. Long windows are no longer rejected for filling late. The long start hides slow start-up from tuning: the new `RLS` choice raises its `RMSE_HZ` from 0.52 to 9.46 Hz on the 1 s step, where tuning and that metric share no samples. The hold limit changed no winner among the registered methods at 10 kHz. Below about 8.2 kHz it can reject a correct 2048-sample `Goertzel` window, and the one selected at 5 kHz is 6.7 times less accurate. An estimate that is repeated as invalid is rejected on records well over the 0.25 s limit, but can still win on shorter ones. A repeated value that is declared valid still wins on a constant tone. Records shorter than the longest window plus 0.1 s give no result. These reports use [schema 2.4](docs/result_schema.md). The default stays `legacy-v1`, and `measured-support-v1` is unchanged. See [the rule, costs and limits](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/SELECCION345.md).
- Show `DYN_RMSE_HZ` in the `ofb smoke` table with `--dynamic`. The default table and the saved reports do not change.
- Read when the two-state Kalman filters [lose a tone at startup](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/CAPTURA279.md). With the frozen tuned noise and RMS amplitude, UKF lost 35 of 720 new 60 Hz records from the matched initial frequency and 96 from 50 Hz. With the original noise parameters no filter lost any, and no 50 Hz record was lost from the shipped 60 Hz state. The twelve losses of #212 come from two draws and are startup losses, not numerical ones. The fixed 20 Hz lower limit of the internal frequency decides whether a record recovers, so the 50 Hz result does not show a robust startup. No default changes.
- Give UKF, CKF, EKF_Freq, Adaptive_EKF and RAEKF a [nominal or initial frequency, a scaled frequency floor and an RMS start](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/KALMAN341.md) with `nominal_hz`, `initial_hz`, `floor_policy: nominal-scaled-v1` and `amplitude_policy: rms-start-v1`. With the unadopted tuned UKF noise at 60 Hz, the higher floor recovered all 27 and 99 lost records of 720 and lost none. The registered capture gains were measured only for UKF, and any fixed floor from 24 Hz did the same there. The RMS start lost 22 other records from a low start and delayed the first usable result by 14 to 18 ms on average from the low and high starts. With default noise it lost records after an initial silence, where the longest wrong but valid output rose from 14.5 to 67.6 ms at 60 Hz. Internal frequencies below the floor are no longer followed. Synthetic. No default changes.
- Tell new measurements from held values, defaults and repaired data with the opt-in [`output-freshness-v1` contract](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/FRESCURA278.md), which adds the time of the data to the time of delivery. IpDFT, FFTPeak and WLS declare it natively, and ZeroCrossing, Goertzel and RDFT through adapters. Every other method is reported with unknown freshness. `ofb matrix run --freshness` [records the states and ages](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/FRESCURA343.md) without changing predictions, masks or scores. No other runner uses it. The contract checks consistency, not truth: an out-of-band tone can still give an `updated` value inside the band.
- Trace the two largest errors of the frozen P03 controls to their causes and pair both controls with versioned methods in a [registered 60-block tail study](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/COLAS280.md). The versioned RLS and ZeroCrossing had lower 99th-percentile error on the two strata chosen for their known failures. The predicted cost of ZeroCrossing after a phase jump was not confirmed, and control rankings change between strata. Synthetic, 60 Hz only. No estimator, default or published control changes.
- Read how the phase at the event and at the start sets the tail errors of RLS and zero crossing in a [registered point-on-wave study](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/PUNTO342.md). The default `RLS` has a start-up error above 0.5 Hz for up to 7.85 s on a synthetic tone, marked valid and not excluded by the default 0.10 s warm-up. Its documentation now warns about it. No default changes.
- Give the nominal frequency with `nominal_hz` to the methods that were fixed at 60 Hz, except the Kalman family. The default keeps every output, and the key does not move the 40 to 80 Hz band, windows in samples or loop gains. In a [registered 20-block check](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/NOMINAL340.md) near 50 Hz it changed no valid output of 16 of 32 methods and hurt some: the mean RMSE of EPLL from 0.8 to 1 s rose from 0.016 to 4.34 Hz. `ofb matrix` does not pass the key to these methods. A configuration that already carried `nominal_hz` can now give different results: 22 methods ignored it and now use it or reject values outside 40 to 80 Hz, and the 8 random-feature regressors rejected it and now accept it. Synthetic data only.
- Check rolling state, covariance, signed derivatives, missing data and archived source identity. The [milestone index](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/V0.5.0.md) links the review records and performance measurements.
- Replay local experiments with `ofb candidate-report` and validate exported results without running the estimator again. The [impulse study](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/IMPULSOS323.md) distinguishes availability from accuracy on two disjoint sets of inputs.
- Verify [registered timing evidence](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/TIEMPOS221.md) against the original exploration and source. Record physical score provenance and separate simulator and estimator costs in the [physical report](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/FISICA234.md).

### Changed

- `ofb smoke` exits 1 before running or writing anything when a recipe names an unregistered scenario or estimator, and lists close matches. Before, it dropped those pairs and could exit 0. `SmokeBenchmarkRunner.run` now raises the registry's `KeyError` before any pair runs, instead of skipping the pair.
- `ofb smoke` exits 1 before running or writing anything when a recipe has an empty scenario or estimator list, and `SmokeBenchmarkRunner.run` raises `ValueError`. Before, it exited 0.
- A scenario listed with different `params` or `mc_perturbations` now gets its own `<scenario>__<hash>` directory in `ofb smoke` and `ofb run`, and its own `ofb run` checkpoint key. `ofb run` compares `params` only, since it does not apply perturbations. Before, the entries shared a smoke report path, and `ofb run --resume` could skip entries that had not run. Other recipes keep their paths, keys and report fields. A checkpoint written for a repeated scenario does not say which parameters it completed, so `--resume` runs those entries again. Removing all but one variant returns that scenario to the plain id: a plain-id record left by an earlier run with other parameters then makes `--resume` skip it, after the "Run config has changed" warning, as before. `SmokeResult.get_pair(<id>, ...)` returns `None` for a repeated scenario; pass the entry name. Smoke documents with a repeated scenario use [schema 2.3](docs/result_schema.md). Repeated estimator entries still share a path.
- Marked `STATUS.md`, `REPORT.md`, `REPORT2.md` and `ISSUES.md` as historical and listed their unregistered scenario names, apart from shorthands such as `G1_E1`.
- Renamed stale identifiers in six example recipes. `quick_smoke_3x3` now runs nine pairs. `q1_benchmark` writes to `artifacts/q1_suite`, separate from the historical reports in `results/q1_suite`; its Gaussian scenario uses `noise_sigma` for 40 dB SNR relative to a unit-peak sinusoid.
- `ofb smoke`, the trace runner and the run plots give single-phase estimators the first voltage channel as a 1-D record. `DynamicPhasor`, `Goertzel`, `IpDFT`, `TFT` and `WLS` now run, and `FFTPeak` windows of 128 to 2048 samples are scored on the signal. Earlier `FFTPeak` results from these paths are not comparable. See the [before and after](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/SMOKE308.md).
- Three-channel records now reach single-phase estimators as phase a. On `UnbalancedSag`, 27 of 40 methods change through the trace runner (`ofb run`, suite, Optuna). Before, 18 of them returned only NaN or a constant 60 Hz without an error. Saved results for that scenario are not comparable, and its phase a has no sag. A plugin estimator that reads several channels must declare `SPEC.is_three_phase`, or it now receives phase a only. See [three-channel records](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.5.0/docs/next/SMOKE308.md#registro-de-tres-canales).
- Tuning records a failed grid candidate and continues. `ofb smoke` reports it in [schema 2.1](docs/result_schema.md), and exits 1 when no pair has a result or 3 when only some have.
- `ofb smoke` no longer selects a candidate that fails on any tuning seed. Before, it ranked the candidate on the seeds that survived.
- `TuningRunner.run` raises `NoValidTrialError` when every candidate fails, instead of returning the default configuration with a NaN score. It raises `ValueError` for records of 10 samples or fewer.
- A smoke pair with no selectable candidate (`no_result`) or a scenario that fails to build (`scenario_failed`) is not run.
- A smoke record with no samples left after warm-up is reported as `no_window` and the pair is not run. Before, the search returned the default parameters.
- Dynamic frequency and RoCoF metrics now use only the configured event window after warm-up. Reports record the `event-intersection-after-warmup-v1` rule. Set `event_pre_s` and `event_post_s` under `metrics` to control the window. RoCoF smoothing uses centered convolution; with the default width of 5, it scores only derivative pairs whose full six-sample support stays inside that window (at most m−5 pairs for a window of m samples, before support clipping). To reproduce prior dynamic values, use the source at `9f30d2a` (`0.5.0.dev0`). Frozen study records remain unchanged. A dynamic RoCoF difference requires both smoothed endpoints inside the event. For a window of m samples and smoothing width w, at most max(0, m - w) differences qualify. The automatic detector checks the final possible persistence window and accepts both sample and interval RoCoF references.
- `ofb list`, estimator descriptors and the catalog now label `WLS` as family `Spectral` with complexity O(N), in place of `Recursive` and O(N²). Its outputs, `family_path` and the frozen protocol records are unchanged.
- Removed PI_GRU hidden dimensions incompatible with its bundled checkpoint from the public tuning grid; the checkpoint and default configuration remain at 128 units.
- Align impulse onset occupancy with the scored interval. Earlier noise scores remain valid. Regenerate occupancy and locked stress metadata when comparing those diagnostics.
- Compute physical frequency errors in floating point before squaring. Recompute any earlier scores that used integer or low-precision inputs.

### Reproduction

- Keep the original distribution with saved evidence. Exact verification checks the producing version. A verified report may contain failed methods or withheld effects.
- The 60-block tracking experiment uses simulated 50 and 60 Hz inputs. It does not establish field accuracy, instrument latency or compliance with a measurement standard.

## [0.4.0] - 2026-12-19

### Added

- Run paired Monte Carlo studies, verify recorded inputs and explore errors across time windows in offline reports. The research protocols cover noise families, TKEO, zero crossings and a 40-method catalog.
- Enable causal five-sample impulse filtering for Hilbert_IF with `robust_policy: median5`. The legacy default remains available for historical reproduction. See [coverage, acquisition delay and limitations](docs/next/HILBERT214.md).
- Compare selected native and WebAssembly kernels on identical inputs, with browser-local experiments and export verification. Acceleration remains experimental.
- Inspect scenario provenance and model limitations for OpenDSS, ANDES and a reduced electromagnetic transient case.

- Compare phase estimates with a separately supplied frequency record using `ofb reference`. Both methods use the same observation midpoints. The output records gaps, data age, input hashes and declared reference uncertainty.
- Reproduce the Czech Metrology Institute PMU comparison at 246 midpoints. The source log marks this run `Fail`. Its programmed setpoint lacks a measurement of the frequency delivered to the device.
- Run Prony, ESPRIT, MUSIC and Hilbert instantaneous frequency on causal voltage windows. Eight random-feature regressors fit linear readouts on a separate synthetic dataset before evaluation.
- Use `ofb matrix plan`, `run` and `verify` to audit 40 estimators across 28 scenarios. Each seed gives 1,120 combinations. The report separates scores, observations without a reference, unavailable methods, invalid outputs and execution errors. One trial measures coverage only.

### Changed

- Build release distributions from the requested Git revision. Replay the pinned catalog from its archived sources with `python -m scripts.reproduce238`.
- Reject inconsistent solver trajectories, invalid regulator bounds, incomplete browser parity evidence and mismatched streaming checkpoints.

- The Chamorro Case 7 playback preserves the CSV time base and identifies the archived simulation by content. It has no independent frequency reference. Supply the playback CSV separately for installed runs. PI-GRU also needs PyTorch and compatible weights.

### Breaking Changes

- Updated phase integrals change some synthetic waveforms even with the same seed. Regenerate paired inputs before comparing runs across versions. For previous results, keep the original generator revision and recorded inputs.
- Replace configuration keys from the eight learning scaffolds with `fs`, `window_size` and `hop_size`. The new implementations reject unknown options.

## [0.3.0] - 2026-12-16

### Added

- Validate frequency agreement on a pinned KIOS field record with `ofb pmu`. Report data age and common support. The instrument channel is a comparator.
- Explore a paired fault study, a catalog of registered methods and scenarios, and a local WebAssembly phase calculation on [GitHub Pages](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/).
- Use `ofb compare` to recompute paired RMSE effects from verified traces. Choose the bootstrap seed, confidence level and resample count.
- Export a small synthetic claim with `ofb publish --dry-run --export`. Check it against the original private bundle with `--verify`.
- Avoid unnecessary phase reductions in the native EKF kernel. [Paired timings](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/7e8bd84/docs/next/validation/native-030.md) show modest CPU changes and variable elapsed time.

## [0.2.0] - 2026-12-16

### Added

- [Getting started](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/getting-started/) and [instructions for checking signed downloads](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.2.0/README.md#license).
- Local paired experiments with common voltage realizations, explicit references and saved predictions for independent rescoring.
- Optional C++17 CPU kernels for the paired IBR workload, including a pure Python fallback and cross-platform parity tests.
- A six-method diagnostic pilot, paired window contrasts, waveform generators, CSV input and standalone starter projects.
- Offline HTML, PDF, SVG, LaTeX, Parquet and Excel exports, with a runnable analysis notebook.
- PMU frame controls, a processing-clock simulator, resource budgets and measured scaling reports.
- Per-process replay of 12 controls with explicit PLL acquisition and 24 reports per control.
- Separate per-method throughput calibration for comparing paired execution times.
- Experimental SNR-dependent hybrid controls with two held-out studies. Neither study met the 5% gain criterion across all noise levels. See [the validation records](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/tree/71a1586/docs/next/validation/records).
- Experimental phase fusion with spectral acquisition and SNR-dependent phase weights. The [registered mixed-panel study](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/ec9d34b/docs/next/validation/hybrid_phase.md) observed 15–25% lower mean absolute frequency error than the best original control by noise level. It uses a one-second record with a frame age of 249.95 ms.

### Fixed

- Corrected the packaging license to match the existing Apache-2.0 license and preserved upstream notices.
- Separated experimental eligibility from exploratory coverage and kept undefined reference derivatives out of scoring.
- Aligned RLS decimation with the reference configuration and documented transient limitations.

### Changed

- The supported CLI is `ofb`. The `pyopenfreqbench` alias and `run_bench` accept installed-package workflows.
- Existing outputs are preserved by the study workflow. Use a fresh directory for each export.

### Breaking Changes

- Source builds now require `setuptools>=77.0.3` for SPDX license metadata. Update pinned build environments before installing the source archive. The minimum Python version remains 3.10.
