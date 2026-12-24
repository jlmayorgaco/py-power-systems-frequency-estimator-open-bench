# Compare your own estimator

The experimental `research-v1` profile runs a local frequency estimator against two built-in controls. OpenFreqBench creates the signals, runs each method on the same observations and records every planned trial. You only need to implement your algorithm.

For a larger comparison, [reuse the full paired study](panel.md) to score the same method against 16 paper-P03 controls across 40 conditions.

## Run a first comparison

Use OpenFreqBench 0.5.0 for the diagnostics and contract checks in this guide. The [0.4.0 guide](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/v0.4.0/) covers the earlier workflow. Verify archived reports with the distribution that produced them.

[Install the package](getting-started.md) in a virtual environment and choose a new directory for each run.

```sh
ofb new-method method.py
ofb check-method method.py
ofb benchmark method.py --trials 2 -o preview
```

Open `preview/index.html` locally. This short run checks the interface. Both controls run even if your algorithm fails. A failed prediction leaves a row in `scores.csv`. Edit `method.py` and run the full experiment.

```sh
ofb benchmark method.py --workers 4 -o results
ofb verify-benchmark results
```

The default is 60 trials per condition and one worker. Four local worker processes can reduce elapsed time. The benchmark writes 300 records with three prediction vectors each. It never uploads results. Use only trusted files. Python code runs with your account privileges, including during loading. There is no sandbox.

## Choose one interface

| Interface | What your method sees | What to return |
| --- | --- | --- |
| Streaming | `create(fs_hz, nominal_hz)` once per trial, then `update(v_pu, t_s)` in sample order | One frequency in Hz, or `None` while unavailable |
| Offline | `estimate(t_s, v_pu)` receives a private copy of both complete vectors | A real frequency vector in Hz or a pair of frequency and boolean validity vectors |

Define exactly one entry point. The generated streaming example smooths the voltage over about one eighth of a nominal cycle, rearms below −0.25 pu and interpolates positive crossings. It expires after two nominal cycles without a crossing. Its delay and amplitude assumptions affect the result. Replace the algorithm in `update` to try your own.

An offline interface check can return a fixed negative control. It will score perfectly on constant 60 Hz cases and fail to follow the ramp.

```python
import numpy as np

def estimate(t_s, v_pu):
    return np.full(t_s.shape, 60.0)
```

The harness withholds event parameters, seeds and targets from both interfaces. Each trial loads a fresh module from the same source bytes. Imported libraries, random generators and other process state can persist. Use a local seeded generator if needed and record its settings and the environment separately. Use NaN for unavailable array values. A mask must be explicit and boolean. A finite zero counts as a measurement. Invalid shapes, complex values, masked arrays and boolean frequencies fail the trial.

## What the experiment measures

Each phase-A voltage record has 20,000 samples over two seconds at 10 kHz. The sinusoidal peak is initially 1 pu. Each condition uses the same 60 seed numbers, starting at 41000. Gaussian cases reuse standardized draws within each seed. Draws across conditions must not be pooled as independent replicates.

| Signal | Disturbance | Scored range in sample indices, stop excluded |
| --- | --- | --- |
| IBR fault | At 0.5 s, +45° phase step, sag to 0.75 pu, +0.15 pu DC with 30 ms decay, −2 Hz/s for one second, noise SD 0.005 pu | [5000, 5167), [5000, 6000), [6500, 10000) |
| Gaussian | Fixed SD 0.01 pu | [5000, 20000) |
| SNR sweep registry case | Fixed SD 0.05 pu in this profile | [5000, 20000) |
| Increasing noise | SD increases by 0.1 pu per second from zero | [5000, 20000) |
| Impulses | Independent arrivals with probability 0.05 per sample, signed exponential amplitudes of mean magnitude 5 pu | [5000, 20000) |

The target is the regular derivative of the fundamental phase divided by 2π. It excludes the impulse at the phase step. The first two windows overlap. The controls are `ZeroCrossing` and `EKF_Freq`. Each method uses its latest available output at the sample time. Held outputs count as available. An offline algorithm can look ahead, so a smaller error alone establishes neither real-time performance nor lower latency.

## Read the evidence

1. Inspect the first planned IBR trace, including missing predictions, and the minimum coverage table. The chosen seed is independent of the result.
2. For each trial and window the scorer takes the intersection of the three valid masks and the finite reference. It computes each method's RMSE over that same intersection in mHz. If any trial falls below 95% coverage, fails, or repeats an input within the condition, both effects for that window are withheld. Never replace missing estimates with zero or change the seeds until a comparison passes.
3. Read differences as candidate RMSE minus control RMSE, averaged over trials. Negative values favor the candidate on the shared observations. Selective missingness can still bias comparisons. There is no overall winner.
4. With at least 60 distinct eligible trials, the report gives pointwise 95% percentile intervals from 10,000 paired resamples of whole trials. Shorter complete runs show diagnostic means only. Keep the reported precision in `summary.csv` for analysis.

### Recheck without loading the algorithm

Keep the manifest SHA-256 printed by the run in a separate record. Use the same software revision and environment when verifying. For example, set `DIGEST` to the retained value in your shell.

```sh
ofb verify-benchmark results --expected-sha256 "$DIGEST"
```

Verification checks file hashes, reconstructs the planned inputs, recalculates scores and summaries and checks the HTML. The vector graphics are covered by hashes. The verifier never imports the estimator. Local checksums alone cannot establish authorship or authenticate a replaced folder. Preserve the exact source, dependencies and environment separately. Avoid opening an untrusted report before verification.

This starter protocol measures simulated frequency tracking. The separate [frequency screens and EMT experiments](protocols.md) cover other questions. A calibrated instrument comparison requires a synchronized reference with documented uncertainty.

## Development checks before 0.5.0

In a checkout with research diagnostics, install the local package with `python -m pip install -e .`. Start with a trusted file in an empty working directory.

```sh
ofb new-method method.py
ofb check-method method.py
ofb benchmark method.py --trials 60 --workers 2 -o study
ofb verify-benchmark study --json
```

The check replays a two-second synthetic input at the profile sampling rate twice with fresh state. A `no_support` status means the method returned no finite estimates on that input. Reproducibility on that signal does not establish performance on the study. Verification distinguishes evidence integrity, candidate execution and statistical support. A valid report can describe a failed run. Keep the printed digest outside the result directory and use the producing distribution for exact verification.

* **Primary comparisons** keep the original shared samples from all three methods. The first two windows overlap.
* **Negative controls** use the same shared samples. The nominal control always reports 60 Hz. The frozen control repeats sample 4,999, immediately before the cutoff. An offline method or a missing sample cannot supply this control. Inspect `controls.csv` and `controls_summary.csv`.
* **Secondary comparisons** recompute the intersection separately for each pair in `pairs.csv` and `pairs_summary.csv`. A missing third method can change which samples contribute. The differences are exploratory. Check the marginal and shared counts before comparing to the primary result.

A nominal predictor can outperform a responsive estimator during the first cycle. Even a clock alone can predict a public event schedule. Assess late tracking and disturbance rejection separately. A held estimate is available but its measurement time can be old. These profiles do not establish device latency.
