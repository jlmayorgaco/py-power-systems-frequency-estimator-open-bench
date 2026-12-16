# 0.2 validation observations

The CSV files contain measurements from synthetic signals. They have no
patient, infrastructure, or field measurements. Start with the protocol
for each study before interpreting the rows.

- [Stationary tones](../hybrid_adaptive.md) and [ramps](../hybrid_ramp.md)
  retain 96 and 144 held-out predictions respectively. Recompute the mean
  absolute error by method and SNR against `true_frequency_hz`. Divide the
  blend MAE by the smallest original comparator MAE and subtract that
  ratio from one. A negative result means the blend was worse. Weights
  multiply the corrected predictions. The ramp file also retains an
  equal-weight comparison.
  The [post hoc diagnostic](../hybrid_diagnostic.md) verifies these CSV
  records and compares the measured gains with fixed-weight optima.
- [Resource trials](../resources_v1.md) retain every report in both
  configurations, including invalid PLL outputs. Use
  `1000 * (finish_elapsed_s - represented_s)` for latency in ms. Keep
  failed readings when calculating coverage. Each replay used the same
  frame digests. The CPU and process environment affects timing.
- `source.json` and `reference.json` are the two unmodified runner
  profiles from [run 49729622985](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/runs/49729622985).
  Use `python scripts/machine_trial.py compare --source docs/next/validation/records/source.json --reference docs/next/validation/records/reference.json --output comparison.json`
  from the repository root with a fresh output path. The saved
  `comparison.json` gives both correction methods.

The protocols were committed in `c05bb9e` and `e05ccd0`. Replaying the
same seeds checks reproducibility. Independent confirmation requires a
new protocol and new seeds.
