# Estimator and scenario panel roadmap

## Coverage today

The built-in registries list 40 estimators and 28 scenarios. Registration alone
does not establish equivalence to another implementation or demonstrate accuracy.
The 16-method comparison panel spans EKF, ESPRIT, IpDFT, Koopman, LKF2, PLL,
Prony, RA-EKF, RLS, SOGI-FLL, SOGI-PLL, TFT, TKEO, Type-3 SOGI-PLL, UKF and
zero crossing. The repository has named counterparts for many of these families,
including `EKF_Freq`, `ESPRIT`, `IpDFT`, `Koopman_RKDPMU`, `LKF`, `SRF_PLL`,
`Prony`, `RAEKF`, `RLS`, `SOGI_FLL`, `SOGI_PLL`, `TFT`, `TKEO_DESA2`, `UKF`
and `ZeroCrossing`. Check the state equations, input channels, tuning and update
policy before treating any as equivalent. The registry has no explicitly named
Type-3 SOGI-PLL. The remaining methods include additional filtering, recursive,
spectral and learned approaches. Learned methods need their training and evaluation
protocol recorded alongside the model configuration.

The F-series comparison panel covers nine ramps, seven magnitude changes, three
modulation cases, three phase jumps, three harmonic levels, five ringdown noise
levels, a frequency step, a tone, an interference case and seven composite cases.
The registry already includes pure tones, Gaussian noise and a sweep, steps and
ramps, modulation, phase jumps and a sweep, impulses, harmonics, interharmonics,
out-of-band interference and composite events. `UnbalancedSag` supplies three-phase
voltages with unequal phase magnitudes and angles. `IBR_Fault_v1` exposes sag,
phase jump, decaying DC and noise parameters. These provide useful starting points
for matched comparisons. A single-phase result cannot establish performance under
three-phase negative sequence.

## Priorities

1. **Publish a coverage map.** Map the 16 methods to repository implementations
   by equations, state initialization, sampling rate, nominal frequency, inputs,
   validity and refresh policy. Record differences and unresolved mappings.
   Audit clean off-nominal tones and startup for RLS and EKF variants before
   interpreting disturbance rankings. Keep learned-method training splits and
   model provenance explicit.
2. **Build matched severity sweeps.** Use common phase and noise draws across
   methods and conditions. Sweep signed ramps, magnitude and phase steps, AM/FM,
   harmonic distortion and ringdown SNR. Include clean controls and both 50 and
   60 Hz where supported. Record whether SNR is relative to pre-event or local
   voltage. Add colored-noise and burst tests alongside the existing Gaussian and
   impulsive cases, with documented spectra or burst parameters.
3. **Separate transient factors.** Extend the composite cases with independent
   switches for phase jump, sag and decaying DC, including signed jumps and DC
   polarity. Vary decay time and event position relative to each estimator's
   frame refresh. State whether the reference follows the carrier through a phase
   jump. Test paired interactions against the ramp-only control.
4. **Evaluate unbalance through a three-phase path.** Sweep positive/negative
   sequence content, affected phases and sag depth. Document the input transform
   and reference. Compare methods with matched input access and report phase-wise
   results separately when a method accepts only one channel.
5. **Report timing and uncertainty.** Score baseline, onset, early, recovery and
   late windows at full sample rate and at 50/100 reports per second over all
   offsets. Retain validity and output age. Resample paired waveform blocks for
   uncertainty, keeping offsets within each block. Report missing support and
   distinguish descriptive rank reversals from resolved differences. Reserve
   held-out conditions for final evaluation and publish configurations and seeds.
