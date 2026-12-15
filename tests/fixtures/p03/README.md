# P03 contrast fixtures

`manifest.json` and the three CSV files are explicitly synthetic input controls. They contain no P03 outputs and no result from another estimator:

- `sine.csv`: 60 Hz stationary sine with a fixed 0.2 rad phase.
- `ramp.csv`: 60 Hz carrier with a +1 Hz/s ramp beginning at 0.1 s; frequency is the derivative of the phase.
- `phase_jump.csv`: 60 Hz carrier with a 30 degree phase jump at 0.1 s; the frequency reference remains 60 Hz away from the discontinuity.

Each trace provides `time_s`, `voltage_pu`, and `reference_hz`; manifest records sample rate, nominal, case parameters, units, and SHA-256. The input controls have no estimator mask or estimator code fingerprint, by design. They are not valid result extracts until a method supplies those fields.

## Portable result extract contract

`python scripts/import_p03_cases.py extract.json` validates one JSON result object. Required fields include case and method IDs, implementation ID, nominal, sample rate, parameter mapping, units, source provenance, 64-digit code SHA-256, an explicit availability flag and boolean validity mask, time, voltage, reference, and estimate vectors. Missing items are reported and reject comparison. Keep the three implementations as separate objects: the Q1 adapter, its computation core, and the external P03 implementation. Do not infer that shared names imply shared equations.

The regression tests create small synthetic result arrays solely to exercise compatibility checks. They report accuracy against the declared truth separately from parity between outputs. A pair with different method definitions is labeled a definition divergence; same method IDs can be checked for engine parity. First mask disagreement retains sample index and both values. Error summaries report valid count and MAE per supplied region. No external package, historical result, or P03 import is required.

## Evidence needed for historical equivalence

A real contrast needs matched nominal and rate, exact time and voltage vectors, scenario parameters and units, mask policy, code fingerprints/revisions, estimator configuration, and any algorithmic initialization/latency convention. If a mask or code identity is unavailable, record that absence. Existing Q1 names `ZeroCrossing` and `EKF_Freq` are not treated as equivalent to P03 `ZCD` and `EKF`; no P03 output extract is bundled here, so no historical performance/equivalence claim is made.
