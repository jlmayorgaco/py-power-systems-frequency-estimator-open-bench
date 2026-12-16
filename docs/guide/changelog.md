# Changes

## OpenFreqBench 0.4.0 under development

Use a source checkout for these changes and record its commit. The latest signed
download is [OpenFreqBench 0.3.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.3.0).

- [Compare phase estimates with a separate frequency record](reference.md) at shared midpoints. The [laboratory example](calibrator.md) retains the source test's `Fail` status and explains the limits of using a programmed setpoint.
- Inspect coverage for [40 estimators and 28 scenarios](coverage.md) with [`ofb matrix`](matrix.md). New methods include Prony, ESPRIT, MUSIC, Hilbert instantaneous frequency and eight random-feature regressors with fitted linear readouts. A single trial cannot establish a ranking.
- Keep the original inputs when reproducing older studies. Changes to phase integration affect some waveforms at the same seed. The simulated Chamorro playback provides timing and voltage only. It contributes no frequency error score.

## OpenFreqBench 0.3.0

Explore the [local WebAssembly lab](lab.md), [catalog](catalog.md) and [field PMU study](field-pmu.md). [Compare verified traces](paired-effects.md) and [export a submission](exchange.md). The native EKF skips redundant phase reduction. CPU measurements varied across runs.

## OpenFreqBench 0.2.0

This version adds paired IBR studies, verified portable traces, an optional native CPU adapter, uncertainty estimates, offline reports and a private export preview. It separates sample validity, reference time and availability. Package metadata identifies Apache-2.0. The adapted SOGI-PLL component retains its MIT notice.

The phase fusion experiment evaluated 1,728 synthetic records and retained all predictions. With a 249.95 ms frame age, the method reduced mean absolute error by 15–25% against the best original individual control at each noise level. Using equal weights with the same history gave results within 2% of adaptive weighting. The experiment covers smooth ramps and stationary tones. See the [protocol and controls](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/ec9d34b/docs/next/validation/hybrid_phase.md).

The [complete comparison](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/compare/9ddaff04ccb4a7a7d597a2f6ea4d763bc4c5f968...v0.2.0) includes commits that predate the adoption of Conventional Commits.

Use [the release guide](dev/release.md) to verify the package and its provenance.
