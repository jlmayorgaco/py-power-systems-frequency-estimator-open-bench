# EKF_Freq pilot validation

## Scope and implementation

This is a local diagnostic of `EKFFreqEstimator` in `src/openfreqbench/estimators/monophasic/f1_kalman/ekf_freq.py` on `G2_E1_FreqStep`. It is not a confirmatory performance claim. Inputs are a phase-continuous, clean 1 pu sine at 10 kHz, with a 60 Hz to 59 Hz or 61 Hz step at 0.5 s. The scenario truth is checked against the discrete phase increment, `diff(phi) * fs / (2 pi)`, which equals the configured frequency sample by sample.

State is `[phase_rad, angular_frequency_rad_per_second]`; initialization is `[0, 2 pi * 60]` and covariance is `10 I`. The process transition is constant angular frequency with one-sample phase advance; process covariance is `diag(0, q_omega**2)`. Defaults are `q_omega=1.0` (squared in Q) and `r=0.01 V^2`. Measurement is `A sin(phase)` with Jacobian `[A cos(phase), 0]`. Amplitude starts at 1 pu and adapts by EMA coefficient 0.01 toward `sqrt(2)*abs(v)`. The update uses Joseph covariance form, wraps phase to `[0,2pi)`, clamps angular frequency to 20–160 Hz, and marks outputs invalid until more than 333 samples have elapsed; valid range is 40–80 Hz. Timestamps are accepted by the interface but not used in the update; configured `fs` determines sample period.

## Step response observations

The regression test exercises both signs and rejects a constant nominal 60 Hz output: its post-step RMSE over 0.7–1.0 s is exactly 1 Hz in either case. Results use the post-step steady window 0.8–1.0 s and start-up coverage window 0.7–1.0 s. With default settings, the mean EKF estimates in the steady window are 59.301 Hz for the −1 Hz step and 61.265 Hz for the +1 Hz step (biases +0.301 and +0.265 Hz). Coverage exceeds 95% in the latter window. Therefore the current implementation tracks the direction and remains valid, but does not meet a ±0.25 Hz mean-bias criterion; estimates oscillate and cross the nominal frequency. These results apply to this one clean realization and do not characterize noise robustness.

The implementation's `structural_latency_samples()` reports two nominal cycles (333 samples at 10 kHz), while `update` uses a strict `n_samples > latency` condition. In this pilot outputs are scored by their actual validity mask; no invalid sample is replaced by a correct value.

## Prefault residual from MOTOR.md

`MOTOR.md` reports for seed 2684470948 and 0.4–0.5 s a first-trace RMSE of 1.148 Hz for EKF_Freq versus 0.054 Hz for ZeroCrossing. Rebuilding `IbrFaultV1` from `artifacts/ibr-32/evidence/plan.lock.json` and the seed reproduces the stored trace exactly: maximum absolute voltage and frequency-reference differences are both 0. The default sample-wise Python estimator reproduces prefault RMSE 1.148184 Hz and bias +0.288269 Hz in `[0.4, 0.5)`, matching the report. This is before the disturbance at 0.5 s, so the sag, phase jump, DC offset, and post-event ramp cannot be causes.

Controlled diagnostic ablations on the reproduced seed: removing Gaussian noise (0.005 pu) changes RMSE only to 1.147776 Hz, so noise is not the cause. Setting event phase jump to zero, sag to 1 pu, or DC offset to zero individually has no effect in the prefault interval, as expected from their event gating. On a clean, fixed 60 Hz sine in the same prefault window, changing amplitude from 1.0 to 0.75 pu reduces RMSE from 1.147776 to 0.839854 Hz; 1.25 pu raises it to 1.466549 Hz. Starting phase 0 versus pi/2 gives the same result at each amplitude to numerical precision. This implicates initialization/amplitude-model mismatch (the state assumes A=1, with an EMA that adapts from absolute samples) rather than phase offset or noise. It is a demonstrated sensitivity, not proof that amplitude mismatch alone accounts for the full residual.

The declared q/r settings materially affect the residual. With default q_omega=1 and r=0.01 the reproduced RMSE is 1.148184 Hz. q_omega=0.1, r=0.01 reduces it to 0.107451 Hz; q_omega=10, r=0.01 raises it to 8.677314 Hz. Holding q_omega=1 and changing r to 0.001 yields 3.833536 Hz; r=0.1 yields 0.341240 Hz. These are diagnostic one-seed adjustments, not selected settings or confirmatory results. No parameter was adopted and no filter tuning was applied.

## P03 provenance and differences

The read-only P03 reference at `tests/estimators/ekf/test_ekf.py` identifies a different `EKF_Estimator`, initialized with a nominal frequency and DC/quadrature signal states. Its checks use a 50 Hz nominal sine and a 50→52 Hz step, with `q_dc`, `q_alpha`, `q_beta`, `q_omega`, `r_meas`, and output smoothing. `EKFFreqEstimator` here instead uses a two-state phase/frequency model, adaptive amplitude, 60 Hz nominal, `q_omega` and `r`, with no output smoothing. P03's step test also constructs phase with a cumulative sum of the frequency at the current sample, while `G2_E1_FreqStep` integrates the preceding sample's frequency, preserving the boundary convention. These are materially different implementations and test protocols; the P03 tests are not evidence of parity. The reference source and paper provenance/license review should be pinned before making a stronger scientific comparison.

## Limits and next evidence

`tests/regression/test_ekf_freq_pilot.py` provides positive and negative step checks, phase-derived truth, actual validity coverage, and the nominal-output negative control. The exact MOTOR prefault residual and its sensitivity to amplitude, phase, noise, and q/r are reproducible from scenario parameters and seed; archived NPZ files are not required by CI. The diagnostic is still one realization and does not establish general performance or optimal parameters. Any algorithm change needs a new estimator version and renewed parity testing against the native core.
