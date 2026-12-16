# Classical voltage estimators in 0.4.0

[Issue 196](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/196)
covers four scalar estimators for real voltage on a regular sample grid. These
controls use synthetic inputs with known phase. The historical P03 traces,
the frozen study and its two native methods remain separate.

## Availability and configuration

At 10,000 samples/s the defaults give the following timing. All indices start
at zero. The first possible output index equals `structural_latency_samples()`.

| Registry name | Method parameters | Inputs N | First output | Hop H |
| --- | --- | ---: | ---: | ---: |
| Prony | `model_order=4` | 512 | 511 (51.1 ms) | 32 |
| ESPRIT | `model_order=2` | 512 | 511 (51.1 ms) | 32 |
| MUSIC | `model_order=2`, `n_freq_bins=1024` | 512 | 511 (51.1 ms) | 32 |
| Hilbert_IF | `fir_order=63`, `smoothing_win=10` | 650 | 649 (64.9 ms) | 16 |

The first three use `window_size=N` from 32 to 65,536. All accept integer
`hop_size=H` from 1 to N. The configured `fs` in Hz determines spacing.
For an output at k = N − 1 + jH only samples k − N + 1 through k enter the
solve. The window midpoint precedes delivery by (N − 1)/2 samples. Both
frequency and validity are held up to H − 1 further samples. No samples
are backfilled. Reported latency describes acquisition, separate from
the midpoint offset, hold age and computation time.

`reset()` clears all history. A nonfinite voltage or timestamp immediately
invalidates the hold and requires N consecutive fresh inputs. Each frame
is peak-normalized. Peak at or below 1e−12 p.u., relative peak-to-peak
at or below 1e−12, unresolved modes, failed numerical decompositions
and estimates outside 40–80 Hz produce `valid=False`. The compatibility
value for invalid samples is 60 Hz. Preserve the mask from `update()` for
scoring. `run()` and the legacy suite return values alone and cannot prove
coverage. The registered paired runner still enforces its declared 60 Hz
nominal. The direct sample interface and legacy suite also exercise 50 Hz
tones.

## Numerical choices

- **Prony** fits a real linear predictor of order p from 2 to 10 and takes
  the arguments of its characteristic polynomial roots. Its lag in samples
  is max(1, min(floor(fs/500), floor(N/(2p)))). Every possible snapshot
  start contributes. The least-squares fit truncates singular directions
  below 1% of the largest to limit splitting of a varying tone.
- **ESPRIT** and **MUSIC** form the Gram matrix of 16-column snapshots
  with lag D = max(1, min(floor(fs/1000), floor(N/32))). They retain
  eigenvalues above 1e−4 times the maximum, up to the requested rank.
  At least two real directions must survive. ESPRIT uses 2 to 8 poles,
  fits the shift between overlapping subspaces by least squares and reads
  the eigenvalue angles of that rotation.
- **MUSIC** allows 1 to 4 sinusoids, each contributing two real directions.
  It minimizes the steering vector's squared noise projection over 16 to
  16,384 bins spanning 40–80 Hz. A guard bin on either side detects clipped
  peaks. Three neighboring values refine the minimum by quadratic
  interpolation unless the grid already resolves it to numerical precision.
- The three methods above check the candidate f on the full-rate frame x.
  They require `|sum(x[n] exp(j 2π f n/fs))|² > 0.05 N sum(x[n]²)`.
  Prony and ESPRIT select the strongest supported in-band pole. This
  rejects the 940 Hz alias control at 10 kHz. All require fs above 160 Hz.
- **Hilbert_IF** uses a band-limited analytic FIR. The ideal 20–100 Hz
  positive-frequency response gives a sinc prototype modulated at 60 Hz,
  tapered with a Kaiser window (β = 10). Each tap operates on an average
  of D = max(1, round(fs/1000)) contiguous samples. The odd order P
  ranges from 31 to 1023. The FIR consumes (P + 1)D raw samples, capped
  at 65,536, with fs above 200 Hz. It averages S = `smoothing_win`
  successive principal phase increments from conjugate products, converts
  radians/sample to Hz and needs N = (P + 1)D + S inputs. S ranges from
  1 to 256. Analytic magnitude below 10% of the frame peak invalidates
  the estimate.

## Controls and measured cost

The table gives signed mean error (estimate minus reference) in Hz over
valid samples at 10 kHz. Tolerance applies to every valid sample. Each
2,000-sample tone yields 1,489 valid samples for the parametric methods
and 1,351 for Hilbert_IF. All samples after acquisition were valid.

| Method | 50 Hz | 57.375 Hz | 60 Hz | 63.125 Hz | Absolute tolerance (Hz) | µs/input |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prony | −1.16e−14 | +2.85e−15 | −5.34e−15 | +1.91e−17 | 1e−8 | 9.60 |
| ESPRIT | +1.29e−15 | +2.09e−15 | +2.53e−16 | +1.15e−14 | 1e−8 | 7.65 |
| MUSIC | +9.01e−7 | +2.35e−8 | −1.41e−7 | −5.12e−7 | 1e−4 | 8.77 |
| Hilbert_IF | +1.62e−5 | +1.08e−5 | +9.43e−6 | +3.51e−7 | 0.002 | 5.09 |

Timing is median wall time per input across five 40,000-sample runs after
one warm-up run, including the scalar loop and held outputs. The shared
Windows host ran Python 3.13.9 and NumPy 2.5.5. A full solve costs more
than a held output. These averages establish no worst-case deadline.

The [numerical tests](../../../tests/unit/estimators/test_classical_040.py)
also check 1 kHz sampling, repeated resets, prefix equality, a simultaneous
frequency, amplitude and phase step, damped tones, additive noise with seed
196, a second component and failures. The 8 Hz/s ramp control uses the
exact midpoint of each contributing frame, with 0.04 Hz tolerance, and
checks the hold on the publication grid. The ramp informed the rank cutoff
and serves as a regression control. The noisy-tone test uses 0.06 Hz
tolerance. No accuracy guarantee applies during the abrupt transition.
Very weak components, competing in-band tones, filter ripple near the band
edges and aliasing can reduce coverage or bias results.

## Reproduction

Run in the project environment from the checkout root. Keep the revision
printed by Git with the results.

```powershell
git rev-parse HEAD
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
python -m pytest tests/unit/estimators/test_classical_040.py `
  tests/unit/estimators/test_base_interfaces.py tests/unit/estimators/test_scaffold_estimators.py `
  tests/regression/test_prony_missing.py tests/integration/test_legacy_cli.py `
  tests/integration/test_paired_ibr.py tests/regression/test_ekf_freq_pilot.py `
  tests/regression/test_legacy_parity_zero_crossing.py tests/integration/test_pilot_recipe.py `
  tests/integration/test_study_cli.py tests/integration/test_native.py
```

With the same environment, run this Python snippet to reproduce the errors
and timings. The native integration tests use the optional compiled library.

```python
import time
import numpy as np
from openfreqbench.estimators.registry import EstimatorRegistry

fs = 10_000
t = np.arange(40_000) / fs
for method in ("Prony", "ESPRIT", "MUSIC", "Hilbert_IF"):
    estimator = EstimatorRegistry.build(method)
    for hz in (50, 57.375, 60, 63.125):
        v = 0.83 * np.sin(2 * np.pi * hz * t[:2000] + 0.37)
        estimator.reset()
        readings = [estimator.update(float(x), i / fs) for i, x in enumerate(v)]
        err = np.array([r.frequency_hz - hz for r in readings if r.valid])
        print(method, hz, len(err), np.mean(err), np.max(np.abs(err)))
    v = 0.83 * np.sin(2 * np.pi * 57.375 * t + 0.37)
    times = []
    for _ in range(6):
        estimator.reset()
        start = time.perf_counter_ns()
        for i, x in enumerate(v):
            estimator.update(float(x), i / fs)
        times.append((time.perf_counter_ns() - start) / len(v) / 1000)
    print(method, "median us/sample", np.median(times[1:]))
```
