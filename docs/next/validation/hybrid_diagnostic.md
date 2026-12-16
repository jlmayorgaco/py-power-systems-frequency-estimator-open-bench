# Why the frequency blends remain experimental

A later [phase fusion study](hybrid_phase.md) tests a different method with
longer phase history. Its independent observations are reported separately.

The two new studies for [issue 92](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/92)
produced valid predictions on all 240 evaluation records. Neither reached
the specified 5% reduction in mean absolute frequency error (MAE) against
the best raw comparator in **each** noise band. The original acceptance
test stays unchanged.

## Recorded scores and a retrospective check

The [stationary protocol](hybrid_adaptive.md) has 32 evaluation records
per band. The [mixed panel](hybrid_ramp.md) has 48 per band, equally split
between ramps at −2 and +2 Hz/s and stationary inputs. Each method receives
the same voltage waveform. Each comparison uses the same represented time.

Gain is `100 × (1 − MAE / best individual MAE)`. Negative values indicate
higher error. “Recorded” is the gain of the registered blend against the
best raw individual. The two right columns show the largest in-sample
gain for a **single fixed, nonnegative weight vector per band**. The raw
column compares raw blends with raw controls. The corrected column compares
corrected blends with corrected controls. The different denominators
separate calibration effects from fusion effects.

| Panel | SNR | Raw PLL/EKF error correlation | Recorded | Best fixed, raw | Best fixed, corrected |
| --- | ---: | ---: | ---: | ---: | ---: |
| Stationary | 10 dB | 0.950 | −2.07% | +5.25% | +0.11% |
| Stationary | 20 dB | 0.924 | −11.26% | +1.80% | +0.63% |
| Stationary | 30 dB | 0.815 | +0.64% | +12.35% | +1.36% |
| Mixed | 10 dB | 0.954 | −12.80% | 0.00% | +0.14% |
| Mixed | 20 dB | 0.943 | −7.67% | 0.00% | +1.64% |
| Mixed | 30 dB | 0.326 | −6.78% | +20.08% | +0.85% |

At 20 dB the signed errors of the phase trackers move together. Even
choosing fixed weights with access to every true value gives at most
1.80% improvement on the stationary raw records and none on the mixed
raw records. At 30 dB the mixed raw records leave considerably more room.
The experiment did not find a way to realize that gain from observations.

## Reproduce the calculation

Run the following from the repository root with the package dependencies
installed. This reads the [archived CSV files](records/README.md). It does
not run the estimators again.

```sh
python scripts/hybrid_diagnostic.py
```

The script validates the seed schedule, signal parameters, band selection,
weights and reconstructed predictions. It reports the measured scores
under `recorded`. For a retrospective check, let `E` be the matrix of signed
frequency errors with one column per method. The linear program minimizes
the mean of `u` subject to `−u ≤ E w ≤ u`, `w ≥ 0` and `sum(w) = 1`.
The weights are the same for every record in one panel and design SNR.
This calculation uses evaluation labels and is reported separately under
`post_hoc_fixed_convex_bound`. It exports no fitted weights.

These finite-sample bounds apply only to the specified fixed mixtures.
They cannot rule out a method with observation-dependent weights or predict
performance on new data. A future algorithm would need a new protocol,
independent records and a comparison against its individually refined
controls. The existing holdouts are reserved for reproducibility.
