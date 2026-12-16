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

## Held-out results

[Protocol 8d0e9a3](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/commit/8d0e9a3)
and [implementation 2a7e523](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/commit/2a7e523)
preceded the evaluation. All 432 calibration and 1,728 evaluation records
were valid. Each evaluation band contains 576 different waveforms. The
estimated and design bands agreed for all evaluation records. A separate
calculation from the [individual predictions](records/hybrid-phase.csv)
reproduced all six point gains. Each gain is relative to the best
individual **in that band**. Numbers in brackets are paired 95% bootstrap
intervals, conditional on this fitted model and signal grid.

| SNR | Best original MAE (mHz) | Fusion MAE (mHz) | Gain vs original | Best history MAE (mHz) | Gain vs history |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 dB | EKF 3.83556 | 3.24920 | 15.29% [9.58, 20.44] | EKF 3.52434 | 7.81% [3.24, 12.04] |
| 20 dB | PLL 1.18336 | 0.96250 | 18.66% [13.28, 23.56] | EKF 1.10225 | 12.68% [8.18, 16.49] |
| 30 dB | PLL 0.44103 | 0.33104 | 24.94% [19.02, 30.29] | PLL 0.37496 | 11.71% [7.05, 16.00] |

The phase estimator met the registered 5% point criterion in all three
bands. Its longer phase history contributes to the difference from the
original controls. The FFT uses all ten blocks. PLL and EKF history
controls discard the first two during acquisition. The weighted and uniform
blends both use those first two spectral blocks. The adaptive weights alone
reduced MAE by only 1.20%, 1.52% and 1.67% against that uniform blend.

| SNR | FFT weight | PLL weight | EKF weight | Uniform MAE (mHz) |
| ---: | ---: | ---: | ---: | ---: |
| 10 dB | 0.19094 | 0.34562 | 0.46344 | 3.28869 |
| 20 dB | 0.19718 | 0.34989 | 0.45293 | 0.97739 |
| 30 dB | 0.19213 | 0.42596 | 0.38191 | 0.33666 |

### Sensitivity to slope

Each row has 192 records. Re-selecting the best individual within the
subgroup changes the denominator. At 10 dB and +2 Hz/s the gain against
the best history control was 4.40%. The 10 dB interval against history
also extends below 5%. The study supports a panel result for this synthetic
distribution. Keep this method experimental for different conditions,
particularly abrupt phase changes or applications with a tighter delay budget.

| SNR | Slope (Hz/s) | Fusion MAE (mHz) | Gain vs original | Gain vs history |
| ---: | ---: | ---: | ---: | ---: |
| 10 | −2 | 3.21231 | 16.48% | 10.69% |
| 10 | 0 | 3.25131 | 14.93% | 8.18% |
| 10 | +2 | 3.28397 | 12.84% | 4.40% |
| 20 | −2 | 0.95915 | 17.68% | 16.40% |
| 20 | 0 | 0.98705 | 20.44% | 11.40% |
| 20 | +2 | 0.94129 | 17.73% | 8.96% |
| 30 | −2 | 0.33332 | 29.36% | 12.00% |
| 30 | 0 | 0.31490 | 19.25% | 15.04% |
| 30 | +2 | 0.34490 | 25.23% | 8.05% |

## Reproduce and use the estimator

Run these commands from the repository root after installation. The first
reads only the archived CSV. The second regenerates calibration and
evaluation in a new directory. Repeating these seeds tests reproducibility.

```sh
python -m scripts.study_hybrid_phase --audit docs/next/validation/records/hybrid-phase.csv
python -m scripts.study_hybrid_phase --output artifacts/phase-replay --workers 4
```

The [calibration](records/hybrid-phase-model.json) holds the phase
coefficients and regularized second moments. Use the public estimator on
a fresh one-second voltage record as follows.

```python
import json
from pathlib import Path

import numpy as np

from openfreqbench.estimators.hybrid_phase import PhaseBand, PhaseFusionEstimator

path = Path("docs/next/validation/records/hybrid-phase-model.json")
bands = json.loads(path.read_text(encoding="utf-8"))
model = PhaseFusionEstimator({
    int(key): PhaseBand(np.array(b["coefficients"]), np.array(b["moment"]))
    for key, b in bands.items()
})
t = np.arange(10_000) / 10_000
voltage = np.sin(2 * np.pi * 60.17 * t) + np.random.default_rng(7).normal(0, 0.07, t.size)
result = model.estimate(voltage, fs_hz=10_000)
print(result.represented_time_s, result.available_time_s, result.frequency_hz)
```

The input contract assumes an oversampled, single near-nominal component
with residual phase changing by less than half a cycle per block. The
implementation rejects observed increments of 0.45 cycles or greater
and tracker disagreement of at least 0.25 cycles. Aliasing outside that
domain can still escape these checks. Weights correspond to FFT, PLL and
EKF phases, so applying them to the three raw frequency columns does not
reconstruct the phase fit. For end-to-end checks, replay a record with
its saved model and compare estimates to within 1e-9 Hz.
