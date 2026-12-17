# Researcher workflow and review plan

[Implementation queue](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestones) · [Previous measurements](PROTOCOL-EVIDENCE.md)

## Objective and sequence

A researcher writes a single trusted Python estimator. One local command creates the inputs, runs two controls, records the candidate's failures and generates a report. A second person can verify it without loading the candidate. Nothing is uploaded.

1. [#215](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/215) accept a single local frequency estimator without registry edits. A researcher supplies one trusted Python file. OpenFreqBench owns the input, fresh state and validation.

2. [#216](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/216) gate paired window effects on complete shared support. Compare a candidate and both controls only on the same physical instants. Explain every withheld estimate.

3. [#217](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/217) explain estimator behavior with automatic offline figures and tables. Make the output readable without a notebook, a server or an account.

4. [#218](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/218) run and verify a one-command researcher benchmark. Run a trusted method with one command in a clean installation. Generate a complete local report on success and clear failure evidence otherwise.

5. [#219](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/219) challenge the researcher workflow with independent numerical and engineering audits. Review whether a laboratory can reproduce every reported claim and identify unsupported comparisons.

6. [#220](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/220) freeze an interoperable estimator exchange for independent laboratories. Carry the same versioned input, causal declaration and validity contract to MATLAB, Julia, C++ and Rust using an offline file interface.

7. [#221](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/221) separate calibration, confirmatory seeds and algorithm latency. Prevent tuning leakage and retrospective timing alignment from inflating benchmark results.

The first five tickets form a vertical slice for 0.5.0. The last two are follow-ups for 0.6.0 and 0.7.0. Keep the pending 0.4.0 release review and any unpublished material independent. Track loss of common support in [#214](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/214).

## Fixed experiment

The profile `research-v1` uses the registry IBR_Fault_v1, G1_E2_Gaussian_Noise, G5_E20_SNR_Sweep with fixed standard deviation 0.05 pu, G1_E2_Gaussian_Noise_Sweep and G3_E13_Impulsive_Outliers. Use the registry's phase-A observations with their analytical reference at 10,000 samples/s and 60 Hz nominal. Use seeds 41000 through 41059 by default, matched within condition. Compare each condition separately. The 2 s IBR record uses the regular phase derivative as frequency and excludes the distributional impulse of the phase jump from the target. The scorer uses the first cycle, first 100 ms and 150–500 ms after the 0.5 s event. The noise conditions use [0.5, 2) s. No time shifting or fitted alignment.

Compare Candidate, ZeroCrossing and EKF_Freq. The candidate receives a complete time and voltage record in offline mode, or voltage and sample time through a fresh streaming object. Include only samples with finite predictions from all three methods and finite reference. Require a 95% three-way support fraction on each planned trial and unique input digests within each condition. A failed trial blocks its window's aggregate comparison. Report individual validity and missing evidence. Use mean paired RMSE differences in mHz, candidate minus each control. Require at least 60 distinct trials for 95% descriptive percentile intervals using 10,000 whole-trial bootstrap draws and seed 40918. State that the first two windows overlap and intervals are pointwise.

## Run and inspect

Start with the [researcher guide](../guide/researcher.md). See [matrix support](IMPULSE-SUPPORT.md), the [independent review](research-review.md), the [cross-language prototype](../../examples/research_exchange/README.md) and the [split audit](research-split.md). The five-condition profile is a fast entry point. Preserve the scope of the larger paired replication in #209.

## Internal interfaces

- `adapters/research_method.py` exports `load_method(path: Path) -> ResearchMethod` with `.mode` (offline or streaming), `.sha256`, and `.predict(t_s, v_pu, fs_hz, nominal_hz)` returning an independent float64 vector in Hz, NaN for invalid samples. Contract exceptions propagate to the trial runner. No local path or code is stored in reports.
- `application/research_types.py` provides the frozen `Trial` dataclass and `METHODS`, `CASES`. `Trial` fields are `scenario: str, seed: int, signal_sha256: str, time: Array, voltage: Array, reference: Array, predictions: Array, reasons: tuple[str | None, ...]`. Shape of predictions is (3, N) in METHODS order.
- `metrics/research.py` exports `score_trial(trial: Trial) -> list[dict]` with one row per window per method and `summarize(rows: list[dict], scenarios: list[str], seeds: list[int]) -> list[dict]` with one summary per window per control. Flat row keys are scenario, seed, signal_sha256, window, method, expected, valid, common, rmse_mhz, reason. Flat summary keys are scenario, window, baseline, planned, eligible, min_coverage, status, candidate_mhz, baseline_mhz, delta_mhz, low_mhz, high_mhz, reason. Coverage is a fraction, unavailable values are None. Status is ok, diagnostic or withheld.
- `reports/research.py` exports `render_report(folder: Path, plan: dict, rows: list[dict], summary: list[dict], example: Trial) -> None`. The existing folder contains plan.json, scores.csv, summary.csv, summary.json and traces/. The plan keys include profile, mode, method_sha256, seed, trials, scenarios, methods. Write index.html and figures below the folder. The first planned IBR realization is the example. Folder and example belong to the caller.
- `application/research.py`, `io/research.py` and the CLI compose these interfaces. Keep the experiment fixed even when testing a new method.

## Adversarial review

Implementers hand off to independent reviewers. Software review targets tampering, state isolation, invalid plugin output and portability. Mathematical review recomputes scores and signs using a separate calculation and tries to break support gates. Power engineering review checks waveform generation, units, event timing and limits of interpretation. Reviewers must record evidence and unresolved limitations. The maintainers decide whether to accept the feature after all checks.
