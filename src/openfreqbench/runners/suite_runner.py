"""
openfreqbench/runners/suite_runner.py

Parallel Execution Engine for large-scale performance benchmarking over tuning/testing suites.
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass
import logging
import traceback

from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.runners.trace_runner import TraceResult, TraceRunner

log = logging.getLogger("ofb.suite_runner")

# Minimum statistically defensible run count for CLT / bootstrap CI validity.
# 30 is the standard threshold for the central limit theorem approximation;
# raising this above 1 eliminates single-run "Monte Carlo" artifacts.
_DEFAULT_N_RUNS = 30
_DEFAULT_MASTER_SEED = 42


@dataclass
class SuiteRunner:
    """
    Executes a predefined suite (e.g., all tuning scenarios x all estimators)
    using multi-processing for performance.
    """

    parallel: bool = True
    max_workers: int | None = None
    n_runs: int = _DEFAULT_N_RUNS
    master_seed: int = _DEFAULT_MASTER_SEED

    def run_tuning_suite(self) -> list[TraceResult]:
        scenarios = ScenarioRegistry.list_tuning_names()
        estimators = EstimatorRegistry.list_names()
        return self._execute_grid(scenarios, estimators)

    def run_testing_suite(self) -> list[TraceResult]:
        scenarios = ScenarioRegistry.list_testing_names()
        estimators = EstimatorRegistry.list_names()
        return self._execute_grid(scenarios, estimators)

    def _execute_grid(
        self,
        scenarios: list[str],
        estimators: list[str],
    ) -> list[TraceResult]:
        # OFB-027: use SeedSchedule for independent, replayable seeds
        schedule = SeedSchedule(master_seed=self.master_seed, n=self.n_runs)
        seed_list = schedule.seeds()
        tasks = []
        for s_id in scenarios:
            for e_id in estimators:
                for seed in seed_list:
                    tasks.append((s_id, e_id, seed))

        if not self.parallel:
            return [
                result
                for task in tasks
                if (result := self._run_single_task(task)) is not None
            ]

        results = []
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=self.max_workers,
        ) as executor:
            futures = {
                executor.submit(self._run_single_task, task): task for task in tasks
            }
            for future in concurrent.futures.as_completed(futures):
                task = futures[future]
                s_id, e_id, seed = task
                try:
                    res = future.result()
                    if res is not None:
                        results.append(res)
                except Exception as exc:
                    log.warning(
                        "Task failed [scenario=%s, estimator=%s, seed=%d]: %s",
                        s_id,
                        e_id,
                        seed,
                        exc,
                    )
        return results

    @staticmethod
    def _run_single_task(task: tuple[str, str, int]) -> TraceResult | None:
        s_id, e_id, seed = task
        try:
            scenario_cls = ScenarioRegistry.get(s_id)
            estimator_cls = EstimatorRegistry.get(e_id)
            runner = TraceRunner()
            return runner.run(
                scenario=scenario_cls(),
                estimator=estimator_cls(),
                seed=seed,
            )
        except NotImplementedError:
            # Expected for scaffold estimators and unimplemented scenarios.
            log.debug(
                "Skipped (NotImplementedError) [scenario=%s, estimator=%s, seed=%d]",
                s_id,
                e_id,
                seed,
            )
            return None
        except Exception as exc:
            log.warning(
                "Unexpected error [scenario=%s, estimator=%s, seed=%d]: %s\n%s",
                s_id,
                e_id,
                seed,
                exc,
                traceback.format_exc(),
            )
            return None
