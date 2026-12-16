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

The registered run completed once. All 144 calibration records and 144 holdouts
had valid comparator observations. All holdouts produced a valid blend. There
were zero failures. The mixed panel missed the 5% target at every SNR.

| SNR | Best raw | Raw MAE (Hz) | Blend MAE (Hz) | Gain vs raw | Best corrected | Corrected MAE (Hz) | Gain vs corrected | Uniform MAE (Hz) |
| ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 10 dB | EKF | 0.00408074 | 0.00460292 | −12.80% | EKF | 0.00402563 | −14.34% | 0.0101835 |
| 20 dB | PLL | 0.00130216 | 0.00140207 | −7.67% | PLL | 0.00139623 | −0.42% | 0.00838840 |
| 30 dB | PLL | 0.000474633 | 0.000506823 | −6.78% | PLL | 0.000489846 | −3.47% | 0.00845132 |

The following rows separate the holdout by true slope. Each row contains 16
records. Positive gain means lower blend MAE. The uniform control uses the
same corrected frequencies and equal weights.

| SNR | Slope (Hz/s) | Best raw | Raw MAE (Hz) | Blend MAE (Hz) | Gain vs raw | Best corrected | Corrected MAE (Hz) | Gain vs corrected | Uniform MAE (Hz) |
| ---: | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 10 | −2 | PLL | 0.00553480 | 0.00703371 | −27.08% | PLL | 0.00541024 | −30.01% | 0.0131639 |
| 10 | 0 | EKF | 0.00344959 | 0.00352572 | −2.21% | EKF | 0.00352245 | −0.09% | 0.00785794 |
| 10 | +2 | EKF | 0.00298433 | 0.00324933 | −8.88% | EKF | 0.00304812 | −6.60% | 0.00952869 |
| 20 | −2 | PLL | 0.00136592 | 0.00147062 | −7.67% | PLL | 0.00144428 | −1.82% | 0.00790869 |
| 20 | 0 | PLL | 0.00110997 | 0.00124021 | −11.73% | PLL | 0.00122307 | −1.40% | 0.00810332 |
| 20 | +2 | PLL | 0.00143058 | 0.00149538 | −4.53% | EKF | 0.00151054 | +1.00% | 0.00915318 |
| 30 | −2 | EKF | 0.000419261 | 0.000732980 | −74.83% | EKF | 0.000632502 | −15.89% | 0.00869358 |
| 30 | 0 | PLL | 0.000310355 | 0.000372756 | −20.11% | PLL | 0.000351285 | −6.11% | 0.00826739 |
| 30 | +2 | PLL | 0.000527369 | 0.000414734 | +21.36% | PLL | 0.000397877 | −4.24% | 0.00839300 |

The weighted blend improved over the uniform control by 54.80%, 83.29% and
94.00% in the mixed panels. It remained worse than the best raw and corrected
individual at each design SNR. The isolated +2 Hz/s, 30 dB gain against the
raw PLL disappears against the corrected PLL. No parameters were changed
after the holdout.

The stationary SNR fit assigned 32 of the 48 design-30 dB holdouts to the
estimated 20 dB band because ramp curvature contributed to the residual.
Calibration band counts were 48, 80 and 16. This limits how the learned
uncertainty can be interpreted across design SNRs.

`artifacts/hybrid-ramp/results.json` retains the calibration coefficients and
residuals, per-record estimates, errors, SNR, observed RoCoF, weights, failures
and summaries. Run `.venv-ofb/Scripts/python.exe scripts/study_hybrid_ramp.py`
to reproduce in a clean output location. The script refuses to overwrite the
existing evidence.
