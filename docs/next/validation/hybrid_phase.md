# Phase fusion experiment for issue 92

## Prospective design

The [previous studies](hybrid_diagnostic.md) remain part of the record.
PLL and EKF frequency errors often move together. This experiment combines
their phase histories with spectral phase during acquisition. A development
pilot used 72 records per SNR (seeds 9010000 + 100 times the design SNR +
indices 0 through 71). Its measurements informed the design and are excluded
from both fitting and evaluation below.

### Signals and timing

Reuse the [ramp generator](../../../scripts/study_hybrid_ramp.py), offsets
and slopes. Each 1 s record consists of 10,000 unit-peak sinusoid samples
at 10 kHz with uniform phase and independent Gaussian noise. For each of
10, 20 and 30 dB, traverse offsets (-0.8, -0.3, 0.3, 0.8) Hz, then slopes
(-2, 0, 2) Hz/s, then replicates. Frequency at 0.74995 s is 60 Hz plus
offset. All methods receive exactly the same 1 s voltage record up through
0.9999 s, with no lookahead beyond that instant. The frame age is 249.95 ms.

Use consecutive seeds starting at 9100000 + 1000 times the design SNR for
12 calibration replicates per cell, and 9200000 + 1000 times the design SNR
for 48 held-out replicates per cell. This gives 432 calibration and 1,728
evaluation records. The estimator sees no seed, slope, offset, true SNR or
reference phase. Run the held-out set once after committing the design and
implementation. Do not select parameters or seeds from evaluation results.

### Phase measurements and weights

1. Split each record into ten 100 ms blocks. Measure residual phase in cycles
   relative to 60 Hz. Use the Hann FFT coefficient at 60 Hz in every block
   and the block mean of unwrapped PLL and EKF residual phases after 200 ms.
   Use the same SRF PLL and EKF settings as the ramp protocol. Convert PLL
   cosine phase to sine phase and resolve cycle ambiguity against spectral
   phase. Reject invalid post-acquisition samples and ambiguous phase wraps.
2. Assign observed SNR to the existing 5–35 dB calibration bands. Estimate
   noise variance from the mean squared second voltage difference divided
   by six, assuming white noise. Subtract it from mean square voltage for
   signal power. This approximation requires substantial oversampling.
3. Fit each method's unwrapped phase by a quadratic about 0.74995 s. Within
   each observed band, regress phase error in cycles against an intercept,
   local frequency deviation and slope from that method's own quadratic.
   The target is the known generating phase at each block center, modulo a
   cycle. Subtract these predicted biases before fusion. Estimate the joint
   residual second moment over the eight overlapping blocks. Shrink it 30%
   toward its diagonal and add a ridge of one millionth of its mean diagonal.
   Use the [minimum variance weights](../../../src/openfreqbench/estimators/hybrid_adaptive.py)
   on the nonnegative unit simplex. Require at least 48 complete calibration
   records per observed band. Preserve failures.
4. Keep the first two corrected spectral phases. Blend the remaining eight
   using the three SNR-specific reliabilities. Differentiate the quadratic
   fit to these ten phases at the represented time and restore 60 Hz.
   Frequency estimates outside 40–80 Hz are invalid. No clipping or lookup
   of design frequencies is permitted.

### Decision and controls

Keep the [registered mixed-panel criterion](hybrid_ramp.md). At each design
SNR compare mean absolute frequency error in Hz against the best of the
original FFTPeak, SRF_PLL and EKF_Freq outputs on the final half second.
The paired gain is one minus the ratio of the two MAEs. Require at least
5% at **every** SNR and zero failures. Preserve missing observations as
failures. Do not average percentages across noise bands.

Also compare against the best individually bias-corrected history fit
(ten FFT blocks or eight tracker blocks), equal weighting after acquisition
and each slope subgroup. Report separate gains against the history controls
because temporal support differs from the original final-frame readout.
Calculate descriptive 95% percentile intervals with 5,000 paired bootstrap
replicates stratified by offset and slope, RNG seed 9300000 + design SNR.
Re-select the best comparator in each replicate. The threshold concerns the
observed MAE, not an interval endpoint. Preserve per-record estimates and
weights. This is a synthetic test of a 60 Hz frame estimator under smooth
linear ramps and white noise. It does not cover faults, harmonics, other
sample rates, or certification.
