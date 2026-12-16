# Hybrid estimator study protocol and results

## Preregistered protocol

This one-shot synthetic study compares the existing `FFTPeakEstimator`,
`PhaseFrameTracker(SRFPLLEstimator)`, `PhaseFrameTracker(EKFFreqEstimator)`,
and the existing calibrated reliability blend. No estimator or blend code,
configuration, variance, or acceptance rule will be changed after the run.

- Sampling: 10,000 Hz, 1.0000 s (10,000 samples), pure 60 Hz sine, unit peak
  amplitude, independently drawn phase per record, additive Gaussian voltage
  noise.
- Frame: final 0.5 s support, samples 5,000 through 9,999. Its represented
  center is 0.74995 s for every method. FFT uses one 5,000-sample Hann frame;
  phase methods use a 0.5 s window with a 2 frame/s report cadence. Only the
  output representing that common center is scored.
- Calibration: 12 independent noise seeds `931001`–`931012` at 20 dB SNR.
  Method-specific calibration variance is the empirical mean squared frequency
  error relative to 60 Hz over successful calibration records. Failures are
  counted and excluded from that error calculation; fewer than two successful
  records makes that method unavailable to the blend.
- Evaluation: 24 seeds independent of calibration: `932001`–`932008` at 10 dB,
  `933001`–`933008` at 20 dB, and `934001`–`934008` at 30 dB. Noise is newly
  generated for every record and level. The same noisy record and known design
  SNR are supplied to all methods. Because this SNR is shared, the common SNR
  multiplier cancels from normalized inverse-variance weights; the blend uses
  the 20 dB calibration variances at all evaluation levels.
- Metrics: frequency MAE in Hz by method and SNR among successful estimates,
  with attempted/success/failure counts reported separately. Blend improvement
  is `(best individual MAE - blend MAE) / best individual MAE`; positive values
  favor the blend. The target is at least 5% at each level. Failed estimates
  are not imputed or silently counted as correct.

## Execution and results

Executed once with `.venv-ofb/Scripts/python.exe scripts/study_hybrid.py` on
the registered seed set. All 12 calibration records succeeded for each method;
the 20 dB calibration MSE variances were `7.43984e-6 Hz²` (FFTPeak),
`3.32775e-6 Hz²` (SRF_PLL), and `2.50253e-6 Hz²` (EKF_Freq). All 24 evaluation
records also produced valid frames from every estimator and the blend; there
were zero failures.

| Design SNR | FFTPeak MAE (Hz) | SRF_PLL MAE (Hz) | EKF_Freq MAE (Hz) | Blend MAE (Hz) | Best single | Blend reduction vs best | ≥5%? |
| ---: | ---: | ---: | ---: | ---: | --- | ---: | :---: |
| 10 dB | 0.005558 | 0.003067 | 0.003120 | 0.002529 | SRF_PLL | 17.55% | Yes |
| 20 dB | 0.002645 | 0.001564 | 0.001464 | 0.001476 | EKF_Freq | −0.76% | No |
| 30 dB | 0.000817 | 0.000536 | 0.000578 | 0.000557 | SRF_PLL | −3.94% | No |

Thus the registered 5% criterion is reached only at 10 dB, not at 20 or 30 dB.
The same supplied design SNR applies to all three methods on each record, so
its multiplier cancels from normalized weights. Weights remain fixed by the
20 dB calibration variances: 16.11% FFTPeak, 36.01% SRF_PLL, 47.88% EKF_Freq.
The blend does not adapt relative weights across SNR levels in this study.

Raw generated voltage traces are not persisted;
`artifacts/hybrid-study/results.json` stores seeds, design parameters,
per-record estimates/errors/status, calibration variances, normalized weights,
aggregates, and failure counts for audit and reproduction.

## Limits

The synthetic test covers stationary pure tones and independent AWGN only. The
three estimators process the same signal, so their errors can be correlated;
the blend's nominal independent-error uncertainty is not an empirical
confidence interval. A shared supplied SNR does not produce adaptive relative
weights across methods. The outcomes do not establish field performance,
transient behavior, or the 5% criterion beyond these seeds and conditions.
