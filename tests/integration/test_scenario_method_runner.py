"""Integration test for the ScenarioMethodRunner Monte Carlo loop."""

from __future__ import annotations

from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.estimators.zero_crossing import ZeroCrossingEstimator
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.scenario_method_runner import ScenarioMethodRunner
from openfreqbench.scenarios.g1.e2_pure_60hz import G1_E2_Pure_60Hz


def test_scenario_method_runner_three_seeds():
    scenario = G1_E2_Pure_60Hz(fs_hz=10_000.0, T_s=0.5)
    estimator = ZeroCrossingEstimator()
    cfg = MetricConfig(fs_hz=10_000.0, f_nom=60.0)
    runner = ScenarioMethodRunner(n_runs=3, master_seed=17, cfg=cfg)
    result = runner.run(scenario, estimator)
    expected = SeedSchedule(master_seed=17, n=3)
    assert result.n_runs == 3
    assert result.seed_schedule is not None
    assert result.seed_schedule.seeds() == expected.seeds()
    assert result.seed_schedule.seed_hash() == expected.seed_hash()
    assert [trace.seed for trace in result.traces] == expected.seeds()
    assert all(trace.scenario_id == scenario.scenario_id for trace in result.traces)
    assert all(trace.method_id == estimator.NAME for trace in result.traces)
    assert "RMSE_HZ" in result.aggregated
