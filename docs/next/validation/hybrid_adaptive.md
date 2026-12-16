# Adaptive hybrid v2: prospective protocol

## Locked design

This is a new experiment and estimator. The v1 implementation and historical
study are unchanged. The target is at least 5% lower mean absolute frequency
error (MAE) than the best individual raw estimator at **each** of 10, 20 and
30 dB, with zero failures. The holdout will be run once; no parameters or rules
will be selected from its outcomes.

- Generate 1 s, 10 kHz, unit-peak sine records with independently seeded uniform
  phase and zero-mean Gaussian noise. Noise variance is `0.5 / 10^(SNR/10)`.
  Frequencies are 60 Hz plus one of `[-0.8, -0.3, 0.3, 0.8]` Hz, eight records
  per offset at each SNR in each split. Frequencies and seeds are known only to
  the study generator and scorer.
- Calibration seeds: `951001`–`951032` at 10 dB, `952001`–`952032` at 20 dB,
  `953001`–`953032` at 30 dB. Holdout seeds: `961001`–`961032`,
  `962001`–`962032`, `963001`–`963032` respectively. Offset order cycles through
  the listed values. The splits are disjoint.
- Every method sees the same record. Score the final 5,000 samples (0.5 s),
  represented center 0.74995 s. FFTPeak uses its Hann window; SRF_PLL and
  EKF_Freq use the existing `PhaseFrameTracker` on the same support. Estimator
  settings are the v1 settings: FFTPeak window 5,000, default PLL, EKF
  `q_omega=1`, `r=0.01`. No estimator receives frequency truth or a seed.
- Estimate SNR from the final waveform by fitting sine/cosine/DC at the median
  of the three observed frequencies. Use fitted sinusoid power over residual
  noise variance. Assign bands `[5,15)`, `[15,25)`, `[25,35]` dB; reject values
  outside this range. Calibrate each band from records assigned by estimated
  SNR, using only complete valid records. Require at least 12 per band.
- In each band and for each method, regress signed frequency error on an
  intercept and observed frequency minus the fixed 60 Hz reference. Subtract
  predicted bias from each observed frequency. Estimate the 3-by-3 covariance
  from calibration residuals; shrink 10% toward its diagonal and add a ridge
  of `1e-6 * trace(covariance) / 3`. Choose nonnegative weights summing to one
  that minimize the regularized variance, enumerating all nonempty subsets.
  Inference receives aligned estimates, their support waveform and sampling
  rate, and calibration coefficients only. It receives no truth, event or seed.
- Report per-record raw and bias corrected estimates, SNR, band, weights,
  fused estimate, errors and failures. Report MAE and coverage for every
  method and blend at each SNR, and reduction versus the best raw individual.
  Also compare against the best bias corrected individual to distinguish
  calibration gains from fusion gains. Any failed record is counted, never
  imputed; a band with failures cannot meet the target.

## Results

Pending the single held-out run. The study writes
`artifacts/hybrid-adaptive/results.json` with calibration and holdout evidence.

## Scope

This experiment covers stationary tones and AWGN. The SNR estimate assumes a
single sinusoid, and the covariance and bias models are conditional on the
calibration distribution. Shared waveform errors can be correlated. The
reported gain is descriptive for these seeds and offsets; it does not establish
performance for transients, harmonics, other noise, or other frequencies.
