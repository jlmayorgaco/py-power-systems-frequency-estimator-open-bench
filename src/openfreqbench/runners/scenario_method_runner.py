"""ScenarioMethodRunner: Monte Carlo loop for one scenario x estimator pair."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.estimators._base import BaseEstimator
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.trace_runner import TraceResult, TraceRunner
from openfreqbench.scenarios._base import ScenarioBase
from openfreqbench.stats.aggregate import aggregate_monte_carlo


@dataclass
class ScenarioMethodResult:
    scenario_id: str
    method_id: str
    n_runs: int
    traces: list[TraceResult]
    aggregated: dict[str, dict[str, float]]
    method_params: dict[str, Any] = field(default_factory=dict)
    seed_schedule: SeedSchedule | None = None


class ScenarioMethodRunner:
    def __init__(
        self,
        n_runs: int = 100,
        master_seed: int = 0,
        cfg: MetricConfig | None = None,
    ) -> None:
        self.n_runs = n_runs
        self.master_seed = master_seed
        self._trace_runner = TraceRunner(cfg=cfg)

    def run(
        self,
        scenario: ScenarioBase,
        estimator: BaseEstimator,
    ) -> ScenarioMethodResult:
        from openfreqbench.core.registry import EstimatorRegistry

        # OFB-027: independent seed schedule — replayable from (master_seed, n_runs)
        schedule = SeedSchedule(master_seed=self.master_seed, n=self.n_runs)
        seed_list = schedule.seeds()

        traces = []
        for seed in seed_list:
            est_clone = EstimatorRegistry.build(
                estimator.NAME,
                config=estimator._params,
            )
            traces.append(self._trace_runner.run(scenario, est_clone, seed=seed))

        # OFB-030: pass seed provenance into aggregation
        agg = aggregate_monte_carlo(
            [t.metrics for t in traces],
            cfg=self._trace_runner.cfg,
            seeds=seed_list,
            n_runs_attempted=self.n_runs,
        )
        return ScenarioMethodResult(
            scenario_id=traces[0].scenario_id,
            method_id=traces[0].method_id,
            n_runs=len(traces),
            traces=traces,
            aggregated=agg,
            method_params=estimator._params.copy(),
            seed_schedule=schedule,
        )
