# Learning model checks for 0.4.0

The eight models in [#197](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/197) are random-feature regressors. **Only the linear readout and intercept are fitted.** Their encoders have frozen random weights. These results measure frequency recovery on stationary synthetic sine waves. They do not establish the accuracy of end-to-end training, performance on field signals or the relative merits of the eight architectures.

## Model identity and calibration

Each model ID is the registry name below followed by `/random-features-v1`. Record the sampling rate and frame length with the ID. The code and locally generated parameters use Apache-2.0. The base NumPy installation suffices for inference. There are no external checkpoints, downloads or deserializers. The only accepted configuration keys are `fs` (500 to 20,000 Hz), `window_size` (256 to 2,048 samples) and `hop_size` (1 through the window length). Configuration errors and nonfinite generated weights raise errors during construction.

Each class generates frozen projections using a local NumPy `default_rng(197041)` with independent normal entries of variance equal to the inverse input width. Every hidden state has width 12. Recurrent states start at zero for each frame.

| Registry name | Encoder and output sent to the readout |
| --- | --- |
| GRU_Regressor | One GRU layer with reset and update gates, final state |
| LSTM_Regressor | One LSTM layer with input, forget and output gates, final hidden state |
| BiLSTM_Regressor | Two independent LSTMs in opposite directions within the same complete frame, 24 concatenated values |
| EchoState_Reservoir | Tanh reservoir with recurrent spectral norm 0.9, final state |
| TemporalCNN | Two three-tap causal convolutions with tanh, mean pooling |
| TCN_Freq | Input projection and four residual three-tap tanh convolutions at dilations 1, 2, 4 and 8, last position |
| MLP_Window | Two fully connected tanh layers on the 16 lag values |
| Transformer_Freq | Fixed positional embeddings, two attention heads, residual layer normalization and a 24-unit tanh feedforward layer, mean pooling |

The default configuration is `{"fs": 10000.0, "window_size": 512, "hop_size": 128}`. Scale a completed voltage frame by its peak absolute value. For lags `k = 8, 16, …, 128`, compute `sum(x[i] * (x[i-k] + x[i+k])) / (2 * sum(x[i]**2))` over central indices 128 through 383 inclusive. A denominator floor of 1e-12 guards against zero energy. Generally, the stride is `min(window_size // 64, max(1, round(fs / 1250)))` and both margins span 16 strides. Every encoder sees the ordered lag sequence. Four direct correlations at lag positions 1, 5, 9 and 13 accompany the encoded vector. The tests isolate the encoder contribution to the fitted prediction and check that it varies across held-out inputs.

For the calibration corpus `synthetic_sine_40_80_hz_v1`, a separate local `default_rng(197040)` draws 512 frequencies uniformly in [40, 80) Hz followed by 512 phases uniformly in [0, 2π). Each pair generates one unit-amplitude, noise-free sine frame. The same preprocessing applies to training and streaming. Center the feature columns and training targets, solve ridge regression with penalty 1e-5 on the sum-of-squares scale and recover the unpenalized intercept. Construction completes this fit before the estimator receives a sample. A bounded in-memory cache shares read-only weights across runs with identical class, sampling rate, length and stride. The hop changes timing only. Evaluation seeds, scenario metadata and reference values never enter the fit.

## Latency and invalid outputs

The first possible publication is at zero-based index 511 (51.1 ms from the initial sample). The next publication occurs 128 samples later (12.8 ms). The output timestamp is the end of the latest completed window. Both frequency and validity are held between publications. Neither the backward LSTM nor self-attention receives samples beyond that timestamp. The window can smooth transients and the output can be up to 127 samples old.

Nonfinite input or time restarts acquisition. Flat frames, a flat central support and negligible voltage are invalid. Regression overshoot within 0.02 Hz of either endpoint is clamped to that endpoint. Larger excursions are invalid. The finite 60 Hz fallback during warm-up or invalid frames has `valid=False`. Use `update()` to retain the mask for scoring. The convenience method `run()` returns frequencies alone.

## Independent checks

The holdout uses `default_rng(197042)`, drawing 64 frequencies uniformly in [40, 80) Hz, phases in [−π, π) and amplitudes in [0.2, 1.8). A second pass adds independent Gaussian noise of standard deviation `amplitude / sqrt(2000)` to each sample, giving 30 dB SNR relative to ideal sinusoidal power. Each model produced **64 valid predictions out of 64** in both conditions. Each prediction uses the first complete frame after reset. The table reports clean prediction ranges in Hz and errors in mHz. Bias is prediction minus programmed frequency. Each time covers 64 resets and 32,768 streaming calls after construction.

| Model | Clean range (Hz) | Clean bias | Clean RMSE | Clean max absolute | 30 dB RMSE | 30 dB max absolute | Clean / noisy time (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GRU_Regressor | 40.02967–79.77793 | −0.004 | 1.052 | 3.624 | 33.833 | 71.699 | 126.75 / 123.75 |
| LSTM_Regressor | 40.02798–79.77279 | −0.037 | 1.881 | 8.689 | 37.295 | 92.199 | 103.26 / 79.47 |
| BiLSTM_Regressor | 40.02822–79.77368 | −0.038 | 1.714 | 7.806 | 36.651 | 88.777 | 97.39 / 88.91 |
| EchoState_Reservoir | 40.02415–79.77232 | −0.340 | 1.843 | 9.159 | 36.531 | 82.089 | 95.85 / 70.03 |
| TemporalCNN | 40.03236–79.78782 | 0.624 | 2.044 | 6.335 | 40.563 | 107.287 | 65.10 / 91.36 |
| TCN_Freq | 40.02830–79.77225 | −0.648 | 2.290 | 9.227 | 25.168 | 62.888 | 83.25 / 85.48 |
| MLP_Window | 40.02942–79.77223 | −0.113 | 1.994 | 9.253 | 37.009 | 87.556 | 83.12 / 100.47 |
| Transformer_Freq | 40.02720–79.77749 | −0.374 | 2.006 | 3.990 | 39.754 | 103.149 | 98.61 / 70.71 |

The clean and noisy regression limits are 0.02 and 0.2 Hz maximum absolute error respectively. Additional controls cover 40, 49.25, 68.75 and 80 Hz, changing the suffix while holding the prefix fixed, gap recovery, frame timing, reconfiguration, invalid parameters, read-only weights and a fresh calibration after clearing the cache. The measured times are single local observations and vary with load. Accuracy outside the default grid, robustness to harmonics and dynamic tracking require separate experiments.

## Reproduction

The measurements used the #197 working tree based on `f672b72d397d2adcbf3c0ce245d15571c171abe3` with Python 3.13.9 and NumPy 2.5.5 on Windows AMD64. From the repository root with the package and test dependencies installed, record the checked-out revision and run the following commands. The holdout test prints errors in Hz and elapsed time in ms.

```sh
git rev-parse HEAD
python -I -c "from openfreqbench.estimators.registry import EstimatorRegistry as R; print(R.build('GRU_Regressor').latency_samples)"
python -m pytest -q -s tests/unit/estimators/test_learning_040.py -k holdout
python -m pytest -q tests/unit/estimators/test_learning_040.py tests/unit/estimators/test_scaffold_estimators.py tests/unit/estimators/test_base_interfaces.py tests/integration/test_legacy_cli.py tests/integration/test_paired_ibr.py
```
