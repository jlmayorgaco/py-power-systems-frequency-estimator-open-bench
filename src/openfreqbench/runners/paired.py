"""Bind the paired experiment to the existing scenario and estimator registries."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

from openfreqbench.application.paired import (
    BlockMethod,
    EventCase,
    MeasureBlock,
    Method,
    PairedTrial,
    run_paired,
)
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.core.registry import EstimatorRegistry
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.scenarios._base import ScenarioBase


def registered_method(name: str) -> Method:
    """Adapt a default, sample-wise estimator without exposing the target waveform."""
    cls = EstimatorRegistry.get(name)
    if EstimatorRegistry.is_scaffold(name):
        raise ValueError(f"{name} has no implementation")

    def create(fs_hz: float, nominal_hz: float) -> BaseEstimator:
        if cls.SPEC.nominal_freq_hz != nominal_hz:
            raise ValueError(f"{name} does not declare support for {nominal_hz} Hz")
        return cls(config={"fs": fs_hz})

    return Method(name, create)


def run_registered_pairs(
    scenario: ScenarioBase,
    method_names: Sequence[str],
    *,
    master_seed: int,
    n_runs: int,
    method_factory: Callable[[str], Method | BlockMethod] = registered_method,
    protocol: EvaluationProtocol | None = None,
    measure: MeasureBlock | None = None,
) -> Iterator[PairedTrial]:
    """Apply a common deterministic seed schedule to single-event scenarios."""

    def source(seed: int) -> EventCase:
        output = scenario.set_montecarlo_tuning({"seed": seed}).build()
        state = output.state
        if state.v.shape != (len(state.t), 1):
            raise ValueError("Expected one voltage channel with shape (N, 1)")
        if "event_s" not in state.schema:
            raise ValueError("Scenario must declare event_s in its schema")
        return EventCase(
            scenario_id=output.scenario_id,
            seed=state.seed,
            fs_hz=state.fs_hz,
            nominal_hz=state.f_nom_hz,
            event_s=state.schema["event_s"],
            t_s=state.t,
            v_pu=state.v[:, 0],
            reference_hz=state.f_true,
        )

    methods = [method_factory(name) for name in method_names]
    if [method.name for method in methods] != list(method_names):
        raise ValueError("Method factory changed a requested method ID")
    return run_paired(
        source,
        methods,
        SeedSchedule(master_seed=master_seed, n=n_runs).seeds(),
        protocol=protocol,
        measure=measure,
    )
