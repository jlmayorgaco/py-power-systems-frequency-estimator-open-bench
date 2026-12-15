"""Verify all public modules import without error."""


def test_import_openfreqbench():
    import openfreqbench

    assert openfreqbench is not None


def test_import_estimators():
    from openfreqbench.estimators import _base
    from openfreqbench.estimators.zero_crossing import (
        ZeroCrossingEstimator,
    )

    assert _base is not None and callable(ZeroCrossingEstimator)


def test_import_scenarios():
    from openfreqbench.scenarios.g1.e2_pure_60hz import G1_E2_Pure_60Hz

    assert callable(G1_E2_Pure_60Hz)


def test_import_metrics():
    from openfreqbench.metrics.frequency import compute_metrics

    assert callable(compute_metrics)


def test_import_runners():
    from openfreqbench.runners.scenario_method_runner import (
        ScenarioMethodRunner,
    )
    from openfreqbench.runners.trace_runner import TraceRunner

    assert callable(ScenarioMethodRunner) and callable(TraceRunner)


def test_import_core():
    from openfreqbench.core.config_models import (
        BenchmarkConfig,
        load_config,
    )
    from openfreqbench.core.registry import (
        EstimatorRegistry,
        ScenarioRegistry,
    )

    assert callable(BenchmarkConfig) and callable(load_config)
    assert EstimatorRegistry is not None and ScenarioRegistry is not None
