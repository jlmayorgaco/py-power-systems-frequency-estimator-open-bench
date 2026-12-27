# Run the estimator matrix

OpenFreqBench 0.4.0 includes `ofb matrix`. For a comparison with resampling, retained traces and a signed historical recipe, use the [two-method study](getting-started.md). [Browse the measured coverage](coverage.md) to check which outputs were valid before interpreting a difference.

## Start with two methods

Install the checkout with `python -m pip install -e .` in a virtual environment. Run from the root and pick a new directory for each result.

```sh
ofb matrix plan --method ZeroCrossing --method Baseline_Passthrough --scenario G1_E2_Gaussian_Noise --trials 2 --seed 40124
ofb matrix run --method ZeroCrossing --method Baseline_Passthrough --scenario G1_E2_Gaussian_Noise --trials 2 --seed 40124 --workers 2 -o noise
ofb matrix verify noise
```

Trial seeds advance by one. Each trial uses the same voltage array and timestamps for every selected estimator. An estimator receives observations and public settings. The scoring step sees the frequency reference. No timing shifts are fitted to the answer.

## Reproduce all 1,120 cases

Use a source checkout for the Case 7 CSV and PI-GRU checkpoint. The optional CPU installation below was tested on Windows with Python 3.13. Use a supported PyTorch build for your platform. The other methods work without PyTorch. Weights must come from a trusted source.

```sh
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
ofb matrix plan --seed 40124
ofb matrix run --seed 40124 --workers 5 --playback legacy_sgsma/chamorro_case7_3ph.csv --weights legacy_sgsma/pi_gru_pmu.pt -o coverage
ofb matrix verify coverage
```

Set `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and `OPENBLAS_NUM_THREADS` to 1 before the run to limit threads within each worker. A smaller worker count reduces memory use. Use one worker on a laptop if needed. The optional files are outside the wheel. Missing resources produce explicit unavailable or case error rows.

## What each number means

- **Valid fraction** counts outputs marked valid and finite after each update, divided by all input samples. A block method that emits sparsely can have low coverage. Held values count only if the estimator explicitly marks them valid.
- **Individual RMSE** uses each method’s own valid samples, in Hz. Two different supports can produce misleading rankings.
- **Common RMSE** uses the intersection of valid samples across the scored methods for that case and seed. Changing the selection can change the intersection. Compare count and mask hash, since the first and last index alone cannot show holes.
- **Observation only** records output validity without an accuracy score. A missing error is different from zero. Method and case failures stay in the output.

Our one-trial run produced 1,080 scored cells and 40 observations without a reference. Only 1–96 instants per synthetic case were common to all methods. Goertzel, for example, emits once per completed block. In the impulsive outlier case the intersection contained just one instant. **This is an execution test. It cannot establish a winner.** Choose compatible reporting schedules and a repeated, paired protocol for research comparisons.

## Record which outputs are new

A finite output can be a new estimate, a held value or a default. Add `--freshness` to `plan` and `run` to record the `output-freshness-v1` states and data ages of each cell. IpDFT, FFTPeak and WLS declare their own updates. ZeroCrossing and Goertzel use an adapter. Every other method is reported with unknown freshness. Predictions and scores do not change, and a run without the option produces the same files as before. An `updated` output depends on recent samples, but it can still be wrong. With the default FFTPeak, a 150 Hz tone reads as an updated value near 60 Hz.

`freshness_retained` includes samples that the method marked invalid. In silence, FFTPeak is `retained` with `valid=False`, while IpDFT and WLS are `substitute`. Compare these counts with the valid fraction. The plan and the manifest keep their v1 schema names. Only the `freshness` key of the plan tells the two kinds of run apart. See the [states of the contract](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/docs/next/FRESCURA278.md). The columns and their limits are in `docs/next/FRESCURA343.md`.

## Signal and model choices

The 27 synthetic cases use 10 kHz sampling. Each sweep has one declared representative setting. The single-phase view uses phase A, so a sag restricted to phases B and C is invisible in that view. See [case definitions](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/docs/next/validation/scenarios-040.md).

The archived Case 7 simulation supplies 150 kHz observations and no frequency reference. A causal Kaiser filter of length 301 precedes 15:1 decimation. Its group delay is ten output samples. We reserve the first 100 ms to set a common peak scale of √2 times the prefix RMS, then supply the remaining 39,001 samples to every method. The nominal setting is 50 Hz and the observed spectral peak is near 75 Hz. Neither value is a ground truth channel.

PI-GRU uses the archived 100-sample context, a hop of 100 and the frequency head. Its training provenance does not establish an unseen validation split. The other eight learning baselines use frozen encoders and ridge readouts fitted on separate synthetic data. Read the [learning protocol](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/docs/next/validation/learning-040.md) and [classical method checks](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/main/docs/next/validation/classical-040.md).

## Check tracking before comparing methods

The following table records the earlier 0.4.0 candidate before the UKF and Taylor coefficient corrections. See the [new measurement experiments](protocols.md) for the changed behavior.

A one-second clean-tone diagnostic exposed large offsets in several default configurations. At 10 kHz we supplied a unit sine starting at 0.4 rad, then averaged finite estimates over the last 400 ms. The nominal setting was 50 Hz for the 50 Hz tone and 60 Hz otherwise. An estimator can use its own fixed starting frequency. These are output means in Hz, with no tuning.

| Estimator | 50 Hz input | 55 Hz input | 60 Hz input | 64 Hz input |
| --- | ---: | ---: | ---: | ---: |
| ANF | 50.000 | 55.000 | 60.000 | 64.000 |
| UKF | 59.133 | 59.142 | 59.150 | 59.157 |
| SOGI_FLL | 59.133 | 59.542 | 59.913 | 60.188 |
| DSOGI_FLL | 59.263 | 59.626 | 59.987 | 60.274 |
| EPLL | 50.016 | 54.997 | 60.000 | 52.782 |

Check convergence time, initialization and capture range before using these defaults for scientific conclusions. A finite output alone says nothing about tracking accuracy.

## Verify and archive

Save `plan.json`, `rows.csv`, `rows.json`, `manifest.json` and `manifest.sha256` together. Record the displayed manifest digest separately with your commit, OS, dependencies and thread settings. Verification checks internal consistency and file integrity. It does not authenticate an author or independently recompute predictions. To check a numerical result, run the method again and compare the input, prediction and mask hashes and metric values. Floating point differences between platforms may require a documented numerical tolerance.
