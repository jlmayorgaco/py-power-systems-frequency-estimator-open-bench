# OpenFreqBench roadmap

## 2027 planning review

[Audit, proposed dates and acceptance decisions (Spanish)](docs/next/ROADMAP-2027.md) · [Filterable work inventory](docs/next/roadmap-2027.csv) · [Browser migration](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/362)

The 28 December 2026 review covers [69 tracked issues](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227#issuecomment-8157095072), including the 36 proposals filed after the initial review. The CSV keeps the original idea IDs and links each one to its GitHub issue. It separates the signed 0.4.0 release, current development and the experimental browser migration. Dates are review targets. Release checks and independent validation still determine what can ship and which claims the evidence supports.

## Earlier version plan

The sections below preserve the earlier ordering by version. Use the dated review for current priorities and the linked issues for live acceptance status.

The 0.6.0 milestone brings paired frequency experiments to the researcher's own browser. The server distributes versioned files. A researcher can run without an account, retain local results and choose what to share for review.

[Signed releases](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases) · [0.6.0 issues](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/16) · [Roadmap discussion](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/227) · [Protocol evidence](docs/next/PROTOCOL-EVIDENCE.md)

## Browser laboratory · 0.6.0

| Order | Deliverable | Acceptance evidence |
| --- | --- | --- |
| 1 · #239 | C++ stream controls and a separate NumPy interpreter in WebAssembly | Check timestamps, support, failed outputs and fresh-process cost in Chromium and Firefox. Keep per-protocol input hashes. |
| 2 · #240 | Publish a static lab alongside the existing phase demo | Verify the Pages subpath, correct Wasm MIME, versioned bundles, offline use and absence of experiment uploads. |
| 3 · #241 | Run paired trials locally with cancellation and recovery | Expose F01–F40 × 60 draws × 16 pinned P03 implementations. Retain partial results and failures. A first-time researcher must exercise the workflow independently. |
| 4 · #242 | Compare an independent method on the same signal | Demonstrate bounded Wasm v1, reset, clock, delayed estimates, invalid outputs and timeout. Keep credentials out of the execution origin. |
| 5 · #243 | Send a short public result for review | Require consent, preview and a final action on GitHub. Keep raw data and source local. A submitted summary alone cannot earn a verification badge. |
| 6 · #238 | Qualify catalog coverage separately | Account for 40 registry methods × 28 scenarios, unavailable dependencies and source rights. Keep diagnostic scores distinct from reviewed comparisons. |

The [paired campaign](docs/next/PANEL209.md) extends the conference study. Neither a quick Q1 run nor an exploratory catalog slice reproduces the paper. Do not pool results across protocols or treat deterministic repeats as new observations. Independent replication and model provenance remain separate review tasks.

## Release order

Version 0.4.0 is signed and published. Track 0.5.0 distribution and its dependency audit in [#274](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/274). Browser work does not change an earlier release candidate. Existing simulation, feeder and interoperability work retains its own acceptance criteria.

| Milestone | Priority | Issue and deliverable | Evidence for review |
| --- | --- | --- | --- |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | P0 | [#201](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/201) Class-specific frequency and ROCOF screens | Check boundaries, units, gaps and signed bias |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | P0 | [#204](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/204) UKF point geometry | Recover correlated covariance and disclose regressions |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | P0 | [#211](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/211) Taylor coefficient derivatives | Track both signs at 50 and 60 Hz with explicit invalid frames |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | P0 | [#202](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/202) Analytic CLI experiments | Replay all 20 declared cases and verify frame tables |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | P0 | [#203](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/203) Filter execution cost | Compare masks and values before reporting wall time |
| [0.5.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/15) | P1 | [#212](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/212) Kalman tracking sensitivity | Separate training and evaluation, test amplitude and initialization |
| [0.6.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/16) | P0 | [#205](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/205) Reduced IEEE line and ngspice | Check phase voltages against a second solver with step refinement |
| [0.6.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/16) | P1 | [#207](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/207) Resumable paired execution | Compare serial, parallel and restarted studies with corruption controls |
| [0.6.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/16) | P1 | [#206](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/206) Complete feeder and second network | Match all energized phases, then compare switched transients |
| [0.7.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/17) | P0 | [#208](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/208) Calibrated simultaneous reference | Record clock, channel delay, uncertainty and trace rights |
| [0.7.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/17) | P0 | [#209](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/209) Matched Monte Carlo study | Audit input uniqueness, coverage and paired intervals |
| [0.7.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/milestone/17) | P1 | [#210](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/210) Phasor and response tests | Verify amplitude, angle convention, timing and missing outputs |

## Researcher workflow

The [implementation and review plan](docs/next/RESEARCHER.md) tracks the [single-file workflow](docs/guide/researcher.md). It can be exercised independently of release qualification.

| Milestone | Work | Completion evidence |
| --- | --- | --- |
| 0.5.0 | #214–#219, shared support, estimator interface, paired scoring, report, CLI and independent audit | Reproduce the impulse failure and inspect every scored window from a clean wheel run |
| 0.6.0 | #220, cross-language exchange | Repeat a hashed waveform with independent programs, then qualify the packaged adapters in another laboratory |
| 0.7.0 | #221, split integrity and latency | Preserve withheld outcomes on new draws and measure information age and emission delay separately |

## Scientific boundaries

- Preserve the waveform seen by each method. Keep the reference, event schedule and seed outside the estimator. Compare each case at a common set of report times and retain missing outputs.
- Distinguish analytical frequency, a source setting, simulated circuit response, field observations and calibrated measurements. Each supports a different conclusion.
- For the paired study, register 16 or more methods and 40 distinct conditions. Require at least 60 paired draws per stochastic condition. Count repeated deterministic inputs separately. Audit observable diversity before pooling or estimating uncertainty.
- Gate performance claims on equivalent work. Report warm-up, per-method costs, process startup, reports, I/O and checkpoint reuse separately. A successful restart measures saved work.
- Keep the CLI and numerical work local. The site offers methods, recipes and selected examples. New native implementations require numerical parity before switching defaults.

The [March 2026 planning notes](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/80c0a80/ROADMAP.md) preserve earlier proposals. Use the linked issues for the current acceptance criteria.
