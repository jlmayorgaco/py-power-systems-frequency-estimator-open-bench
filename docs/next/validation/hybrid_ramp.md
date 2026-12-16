# Hybrid fusion on frequency ramps

## Prospective protocol

This experiment tests whether observed RoCoF helps calibrate the bias and
uncertainty of the existing FFTPeak, SRF_PLL and EKF_Freq estimates on ramps.
It is separate from the stationary v2 study, whose result remains unchanged.
The target is at least 5% lower MAE than the best raw individual method at
each of 10, 20 and 30 dB on the mixed panel, with zero failures.

- Generate 1 s records at 10 kHz with a unit-peak sinusoid, independent uniform
  phase and AWGN of variance `0.5 / 10^(SNR/10)`. At the common center
  `tc = 0.74995 s`, frequency is `60 + offset` Hz. Frequency at time `t` is
  `60 + offset + r * (t - tc)` Hz. Integrate this expression from zero to `t`
  to generate phase.
- Use offsets `[-0.8, -0.3, 0.3, 0.8]` Hz, slopes `[-2, 0, 2]` Hz/s and four
  independent phase/noise records per cell. For each SNR, calibration uses
  seeds `971001`–`971048`, `972001`–`972048`, `973001`–`973048`; holdout uses
  `981001`–`981048`, `982001`–`982048`, `983001`–`983048` respectively.
  Offset is the outer loop, slope the middle loop, replicate the inner loop.
  All seeds are disjoint. Only the generator and scorer access truth and seeds.
- Score the final 5,000 samples at the same center as v2. FFTPeak uses a
  Hann frame. SRF_PLL and EKF_Freq use `PhaseFrameTracker` with the same
  support, 2 frame/s cadence and v2 settings. The observed RoCoF covariate is
  the arithmetic mean of the PLL and EKF frame RoCoF estimates.
- Estimate SNR exactly as in v2 from a stationary sine/cosine/DC fit at the
  median observed frequency. Use estimated bands `[5,15)`, `[15,25)`, and
  `[25,35]` dB and reject values outside them. The stationary fit can
  underestimate SNR on ramps; record estimated bands and SNR for every trial.
- In each estimated SNR band, fit each method's signed frequency error by
  least squares on `[1, observed frequency - 60, observed RoCoF]` using complete
  calibration records. Require at least 12 records per band. Subtract the
  predicted error from each frequency. Retain calibration residual vectors and
  their observed RoCoF values.
- At inference, compute the residual second moment using Gaussian kernel
  weights in observed RoCoF with fixed bandwidth 1 Hz/s within the estimated
  SNR band. Shrink 10% toward the diagonal and add a ridge equal to
  `1e-6 * trace(second moment) / 3`. Choose nonnegative weights summing to one
  that minimize this matrix's quadratic form, as in v2. The estimator receives
  aligned frames, their waveform and sample rate, and calibration coefficients.
- Report MAE and failures for raw and corrected individuals, the weighted
  blend, and the uniform blend of the same corrected frequencies. Report gains
  against the best raw individual and best corrected individual, overall at
  each SNR and separately by true slope. Include per-record estimates, SNR,
  observed RoCoF, weights and errors. Failed estimates are never imputed, and
  any failure prevents a band from meeting the target. Run the holdout once.

## Results

The held-out run is pending protocol registration by the coordinator. Results
will be stored in `artifacts/hybrid-ramp/results.json`.
