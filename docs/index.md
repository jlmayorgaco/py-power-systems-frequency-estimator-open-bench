# OpenFreqBench documentation

[![Latest release](https://img.shields.io/github/v/release/jlmayorgaco/py-power-systems-frequency-estimator-open-bench?label=latest%20release)](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases)
[![Documentation build](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/actions/workflows/pages.yml/badge.svg?branch=main)](guide/index.md)

Start with [the local workflow](../README.md) or the [Spanish guide](next/USO.md).
Version 0.2.0 is in preparation and the current source reports `0.2.0.dev0`.
The [wheel quickstart](../README.md#quickstart-with-a-downloaded-wheel) runs a
two-trial Python study outside the checkout and verifies and reanalyses its saved
predictions. The Pages workflow is opt-in. The documentation badge links to the
[local guide](guide/index.md).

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
  explains how to check the 240 predictions from the two newer studies.
- [Resource profile and measurement limits](next/validation/resources_v1.md)
- [Work queue](next/README.md) and [contribution instructions](../CONTRIBUTING.md)

Earlier Q1 documents such as [architecture.md](architecture.md) describe the original suites. Use the versioned study guide for `ofb study`.
