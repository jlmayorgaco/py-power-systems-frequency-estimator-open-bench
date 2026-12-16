# OpenFreqBench documentation

[OpenFreqBench v0.2.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.2.0) · [Online guide](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/) · [Download the wheel](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/download/v0.2.0/openfreqbench-0.2.0-py3-none-any.whl)

Start with [Getting started](../README.md#getting-started) to run a verified
two-trial study. Open the [researcher guide](guide/index.md) for the method
interfaces and the [CLI recipes](cli-recipes.md) for Docker, native builds,
wheel installation and exports. The [Spanish guide](next/USO.md) covers the
full workflow in Spanish.

- [Local verification and limitations](next/VALIDACION.md)
- [Architecture and contracts](next/PLAN.md)
- [Numerical reference and C++ implementation](next/MOTOR.md)
- [CPU scheduling and OpenCL measurements](next/ACELERACION.md)
- [P03 methods, scenarios and metrics](next/P03-CATALOGO.md)
- [P03 experiments and figure sources](next/P03-FIGURAS.md)
- [Initial hybrid study](next/validation/hybrid_experiment.md),
  [stationary calibration](next/validation/hybrid_adaptive.md) and
  [mixed ramp experiment](next/validation/hybrid_ramp.md). None met the
  5% improvement target at every SNR. The [diagnostic](next/validation/hybrid_diagnostic.md)
  explains how to check the 240 predictions from the latter two studies.
- [Phase fusion, calibration and example](next/validation/hybrid_phase.md).
  This separate 1,728-record test met the 5% criterion at all three
  noise levels. Results include controls for the longer history.
- [Resource profile and measurement limits](next/validation/resources_v1.md)
- [Work queue](next/README.md) and [contribution instructions](../CONTRIBUTING.md)

Earlier Q1 documents such as [architecture.md](architecture.md) describe the original suites. Use the versioned study guide for `ofb study`.
