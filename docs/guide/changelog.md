# OpenFreqBench 0.2.0

This version adds paired IBR studies, verified portable traces, an optional native CPU adapter, uncertainty estimates, offline reports and a private export preview. It separates sample validity, reference time and availability. Package metadata identifies Apache-2.0. The adapted SOGI-PLL component retains its MIT notice.

The phase fusion experiment evaluated 1,728 synthetic records and retained all predictions. With a 249.95 ms frame age, the method reduced mean absolute error by 15–25% against the best original individual control at each noise level. Using equal weights with the same history gave results within 2% of adaptive weighting. The experiment covers smooth ramps and stationary tones. See the [protocol and controls](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/ec9d34b/docs/next/validation/hybrid_phase.md).

The [complete comparison](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/compare/9ddaff04ccb4a7a7d597a2f6ea4d763bc4c5f968...v0.2.0) includes commits that predate the adoption of Conventional Commits.

Use [the release guide](dev/release.md) to verify the package and its provenance.
