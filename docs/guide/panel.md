# Run the full paired study

Use this study to compare the 16 historical paper-P03 implementations across 40 fixed synthetic conditions. There are 60 distinct realizations per condition. Five additional controls isolate changes in the noise model or available history. If you want to check a method's interface first, use the [five-case workflow](researcher.md).

## Reuse an existing campaign

A colleague with the original traces can give you the complete evidence folder and its SHA-256 digest through a separate channel. Install OpenFreqBench from this checkout with `python -m pip install .`. Keep the folder with `plan.json`, `runtime.json` and `traces/` together. Substitute the digest printed by the original run for `DIGEST`.

```sh
ofb panel verify campaign --expected-sha256 DIGEST
ofb new-method method.py
# Edit method.py here, then run your method on the 2,400 primary records.
ofb panel compare method.py campaign -o candidate --expected-sha256 DIGEST
```

Open `candidate/index.html` locally. The command reads time and voltage from the same records that the 16 controls saw. It evaluates the new method once per primary record and recomputes the controls' scores on the common finite samples of all 17 methods. A negative paired difference means a lower RMSE for the candidate. Read `support.csv` for coverage and missing trials. The command stores predictions, window scores, a source digest and a file inventory. Keep the actual method and its dependencies alongside those outputs.

Only run trusted Python files. They have your account's permissions. Use a `create` factory returning an object with `update` for streaming work or `estimate(t_s, v_pu)` for complete records. The latter can use future samples. Record any tuning and reserve fresh blocks for confirmation. The supplementary controls are excluded from the candidate mean.

## Verify a candidate report

Use the original campaign and its independently retained digest. The verifier
reads saved predictions and recomputes the scores, support, paired effects and
HTML without importing or running the candidate.

```sh
ofb panel verify-candidate candidate campaign --expected-sha256 DIGEST
ofb panel verify-candidate candidate campaign --expected-sha256 DIGEST --candidate-sha256 MANIFEST_DIGEST
```

The optional digest is the SHA-256 of `manifest.json`, retained through a
separate channel. A local manifest and its checksums establish internal
consistency only. Someone can replace predictions and reseal the report.
Even an independently retained manifest digest cannot prove that the named
source produced the predictions, that the method was causal, or that no
tuning or future information was used. Exceptions recorded for wholly missing
candidate predictions are reported as documented exceptions. Their type cannot
be independently authenticated from the arrays. Control failures are counted
separately. Exit status 3 indicates incomplete trials in an otherwise
verified report. All 60 blocks are required for each reported paired effect.

## Generate the historical controls once

Use a clean Python environment with Git. Install the optional dependencies from this development checkout. Supply a trusted local copy of the paper-P03 Git repository with commit `1f0a249989574fd7be402192597ed5a9b46ab220` available. The runner reads the committed Python files and defaults, checks their identities, and runs the estimators locally. Working tree edits to that repository do not change the study.

```sh
python -m pip install ".[panel]"
git clone --no-checkout https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark.git ../paper-P03
ofb panel run --p03 ../paper-P03 --workers 4 -o campaign
```

Allow at least 4 GB for evidence and reports, plus the checkout and Python environment. The decomposition methods can take considerable CPU time. Start with fewer workers on a small machine. Keep a single writer per campaign. The command generates `campaign/report/index.html` after collecting all 2,700 records. Save the printed evidence digest separately.

After an interruption, run the same command with the same source, output folder and numerical environment. Every completed record is checked against its checksum, planned identity, time, waveform and reference before reuse. An uncommitted checkpoint without a checksum is recomputed. Changed settings, a different runtime or corrupt completed records stop the run. Keep the original folder for investigation and use a new folder for a clean retry. Completed estimator failures stay in the record. A completed run or comparison with method failures returns exit status 3. Inspect support and scores even after exit status 0, since limited coverage can withhold some windows.

## Verify and regenerate

```sh
ofb panel verify campaign --report campaign/report --expected-sha256 DIGEST
ofb panel report campaign -o another-report --expected-sha256 DIGEST
```

These commands need neither the external estimators nor Numba. Verification reconstructs signals and checks the records against the frozen plan. The optional report check recomputes the numerical tables and HTML and checks plot hashes against the local manifest. Use the original software and numerical environment for an exact file comparison. A local checksum can detect accidental changes. An independently retained digest binds the plan, recorded numerical environment and raw records. New checkpoints also include an identity derived from the local runner and signal generator. The initial 209-v1 pilot can be read but cannot be resumed with a newer runner. Neither check proves how a third party generated predictions.

## Read the experiment

The target is the regular derivative of fundamental phase, in Hz. A phase jump changes voltage and contributes no impulse to this target. All channels here are simulated phase-A voltages, nominal 60 Hz and unit peak, sampled at 10 kHz. Each primary record has 300 ms of history, the event sample, and 500 ms of follow-up. The algorithm processes the event sample. Scores after the event start 0.1 ms later.

| Conditions | Intervention |
| --- | --- |
| F01–F09 | Signed frequency ramps from −2 to +20 Hz/s |
| F10–F16 | Amplitude steps from −10% to +50% |
| F17–F19 | Amplitude modulation, phase modulation or both at 2 Hz |
| F20–F22 | Phase jumps of +20°, +60° or −60° |
| F23–F25 | Third and fifth harmonics at 2%, 6% or 12% combined distortion |
| F26–F30 | Damped 4 Hz oscillation at 60, 50, 40, 30 or 20 dB |
| F31–F33 | +1 Hz step, noisy tone and a 30 Hz interferer |
| F34–F40 | −2 Hz/s ramp with changes in phase jump, sag, decaying DC and noise |
| N01–N03 | F34 with AR(1), Laplace or sparse gated Gaussian noise at the same expected power |
| H01–H02 | Final 100 ms of F34 or F32 history, with the same event and follow-up samples |

The defaults and exact values appear in `plan.json`. SNR is relative to the nominal sine RMS over the record. Noise is present during initialization. A sag to 0.75 pu lowers the local fundamental SNR by about 2.5 dB. Sparse pulses have no Gaussian background. Some realizations have no pulse during the first 20 ms. Check `inputs.csv` for the realized levels, active samples, lag-one correlation, phase and the constant 60 Hz diagnostic.

## Interpret the tables

* **Scores.** `scores.csv` gives RMSE in mHz before the event [−20, 0) ms and over (0, 20], (20, 100], (100, 300], (300, 500] and (0, 500] ms. Startup covers the first 200 ms or the available 100 ms of short history. At least 95% of the samples in a window must be finite for all 16 estimators. A held output counts as available. The first finite value can be an initialization value.
* **Tails.** `cells.csv` reports minimum coverage, mean trial errors, percentiles, worst trials and the count with a confirmed 20 ms run inside ±0.1 Hz. Its median start time uses observed runs only. Missing samples break a run. A method can stay in band before reacting. The exposure column counts observed time beyond ±0.5 Hz. Threshold comparisons tolerate roundoff of 1e−12 Hz.
* **Weights.** `methods.csv` averages trial RMSE within each block and then across the 60 blocks. Each of the 40 conditions has equal primary weight. The family alternative gives each of ten families equal weight. The nine ramps then have the same combined weight as the single tone.
* **Contrasts.** `pairs.csv` contains the 120 method pairs per case and weighting for each of two windows. `contrasts.csv` changes one condition within method or computes an interaction on the RMSE scale. Unavailable blocks withhold the affected estimate. The 95% intervals use 10,000 paired bootstrap draws of the 60 complete blocks. These are pointwise intervals. Avoid declaring a universal winner from multiple comparisons.
* **Report alignment.** `timing.csv` sweeps all 200 or 100 possible initial offsets at 50 or 100 reports/s in the onset window. It requires every onset sample. The margin count requires differences strictly beyond 10 mHz in both directions, allowing 1e−9 mHz for roundoff. This sensitivity analysis reuses the same records at fixed estimator stride alignment.
* **Waveforms.** `trace.csv` includes the first planned block of F34 and F35, from 20 ms before onset through the following 500 ms, for all 16 methods. The report uses local SVG files with PDF versions for print.

All results describe specific software implementations and settings on synthetic inputs. This experiment does not measure hardware latency, compare calibrated field devices, simulate an EMT network or certify compliance with a standard.


## Audit the 16 historical controls against the registry

Use the same trusted P03 checkout and the optional panel dependencies in a new directory.

```sh
ofb panel audit --p03 ../paper-P03-sgsma-frequency-estimators-benchmark -o audit224
python scripts/check_control_traces.py audit224
```

The first command compares 15 proposed pairs on seven fixed synthetic inputs.
The second command runs from the OpenFreqBench source checkout. It checks the
59.3 Hz crossing times independently and replays a separate SOGI-PLL gain probe.
The gain probe is exploratory and leaves the default comparison untouched.

Open `audit224/index.html` offline. Select a pair and inspect startup, the event or
the largest difference. The table includes the first difference in values or
finite masks. P03 has no validity channel. The post-event column requires finite
values on both sides and local validity. A held value can still be finite.
This is a comparison between implementations. A large discrepancy alone cannot
tell which estimate better tracks the physical signal.

The audit records settings, source digests, declared latencies, nominal repeats and
prefix checks in `audit.json`, `repeat-*.npz` and `comparison.csv`. Exit 3 means at
least one pair was incomplete. Different predictions are valid findings. The CLI
never overwrites an existing audit and does not modify the paired campaign.
