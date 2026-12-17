# Reproduction notes for the frequency and EMT experiments

Measurements on 17 December 2026 used Windows 11 x64, an Intel Core Ultra 9 185H, Python 3.13.9, NumPy 2.5.5 and SciPy 1.18.1. Test runs shared the machine. Wall times are local observations. They do not predict deployment speed. For units, inputs, acceptance checks and measured limits see the [experiment guide](../guide/protocols.md).

## Filter performance

Use the same copy of `scripts/benchmark_sigma.py` with each checkout installed in its own environment. Run from the repository root. Point the second invocation to the first output directory.

```sh
python scripts/benchmark_sigma.py --output artifacts/before
python scripts/benchmark_sigma.py --baseline artifacts/before --output artifacts/after
```

Baseline `80c0a80` and change `a643abc` used seed 123 and one numerical library thread. Time only the update loop including Python result objects. Skip one warm-up, then take five timings over 50,000 samples of G1_E1_1_Pure_60Hz at 10 kHz. Voltage SHA-256 identity `3f4a9502471d7ed51f55128e5ff40e6407d6523f7b591f13ea42998139559729`.

| CKF | Five elapsed times in seconds | Median |
| --- | --- | ---: |
| Original | 2.952, 2.856, 2.832, 2.892, 2.994 | 2.892 |
| Vectorized | 1.830, 1.817, 1.837, 1.755, 1.731 | 1.817 |

The 1.59× ratio applies to this CKF loop. Frequency values and validity flags matched exactly on the tone, G1_E2_Gaussian_Noise and G2_E2_FreqRamp. For the latter two the sample count was 20,000 each. The script permits at most 10⁻⁸ Hz absolute difference with zero relative tolerance. Agreement with the previous implementation leaves its accuracy limitations in place.

## Numerical behavior

UKF changed its sigma point geometry. Use its error results separately from the CKF speed comparison. These are RMS errors in Hz over estimator-valid samples. For the 59.5 Hz control, feed `sin(2π × 59.5 × n / 10000)` for n from 0 to 19,999. Leave all estimator settings at their defaults.

| Input | Valid before and after | Original UKF | Corrected UKF |
| --- | ---: | ---: | ---: |
| Clean 60 Hz | 49,667 | 1.710957 | 1.152295 |
| Noisy input | 19,667 | 1.038899 | 1.152266 |
| Ramp | 19,667 | 2.503813 | 1.123628 |
| 59.5 Hz sine | 19,667 | 0.600855 | 1.164019 |

Both regressions warrant analysis. The moment test uses a correlated covariance with diagonals 2 and 3 and off-diagonal 1.2. It checks the weighted mean and covariance to 10⁻¹² absolute and verifies that using Cholesky rows gives the wrong matrix.

## Execution, restart and memory

The small matrix used `--seed 6150 --trials 10` with DynamicPhasor, TFT and ZeroCrossing on G2_E2_FreqRamp and G1_E2_Gaussian_Noise. Set OMP, MKL and OpenBLAS threads to one. Time from CLI process startup through export verification. Poll the process tree with psutil every 25 ms. The largest sampled sum of RSS can include shared pages more than once.

| CLI execution | Seconds | Sampled tree RSS, MiB |
| --- | ---: | ---: |
| One worker without checkpoints | 3.18 | 118.6 |
| Three workers writing checkpoints | 4.33 | 455.3 |
| Two requested workers, all results cached | 2.07 | 116.1 |

Each output contained 112,238 bytes and the same manifest digest `3cb92021415bd3960eae2e7df06da73f6412148ae477a81a1a7e70936bbc20b8`. The checkpoint files used 83,298 bytes. Worker count and checkpoint writes both changed, so this run cannot isolate either cost. Keep serial execution as the default for small plans.

With the optional CPU PyTorch 2.16.0 runtime, PI-GRU weights and Case 7 playback available, the complete registry ran at `80a67e2`.

```sh
ofb matrix run --workers 5 --seed 40124 --checkpoint-dir artifacts/cache --output artifacts/full
ofb matrix run --workers 1 --seed 40124 --checkpoint-dir artifacts/cache --output artifacts/restored
ofb matrix verify artifacts/restored
```

The initial job took 97.02 s. Reading all completed groups and exporting again took 2.28 s. Both manifests hashed to `b5206215c5af171ae20e2b3ee6c2d3ec8eac1a715f4f7647197b6ebfc11b46e4`. Each included 1,080 scores and 40 observations without truth. Common support ranged from 1 to 96 instants across scored cases. One trial and such sparse overlap do not support a ranking.

## Measurement and circuit evidence

- Two runs of the default `ofb iec-screen` produced identical results. SHA-256 for `reports.csv` was `b1c8aec5c0296e14e2674c2971b43b5466f06bf81cd4708802b757db3266af0f`. Each report remains associated with its method, case, nominal frequency, class, sample and time.
- With dss-python 0.15.7, the pinned full IEEE 13-node snapshots reproduced bus 671 phase A at 0.925508 and 0.949283 pu RMS. The separate ngspice 41 experiment models only the series line and test loads.
- At relative tolerance 10⁻⁶ the finer ngspice run reduced RMS but increased the largest peak discrepancy from 1.01 × 10⁻⁴ to 1.29 × 10⁻⁴ pu. The committed recipe tightens relative tolerance to 10⁻⁸, current tolerance to 10⁻¹³ A and voltage tolerance to 10⁻¹¹ V. Peak discrepancy fell from 1.20 × 10⁻⁵ to 6.13 × 10⁻⁶ pu and RMS decreased on every phase. The regression tolerances were selected during development. Independent validation remains a separate milestone.
