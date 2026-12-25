"""Runners give single-phase estimators a one-dimensional record (#308)."""

from __future__ import annotations

from dataclasses import replace
import importlib.util
from typing import Any

import numpy as np
import pytest

from openfreqbench.core.config_models import EstimatorCfg, ScenarioCfg
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator, estimator_voltage
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningSpec,
)
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner
from openfreqbench.runners.trace_runner import TraceRunner

SCENARIO = "G1_E1_1_Pure_60Hz"
OPTIONAL = {"PI_GRU": "torch"}
METHODS = [
    name
    for name in EstimatorRegistry.list_names()
    if not EstimatorRegistry.is_scaffold(name)
]


def _smoke(method: str, scenario: str):
    runner = SmokeBenchmarkRunner(
        n_runs=1,
        n_tune_eval=1,
        cfg=MetricConfig(fs_hz=10_000.0, warm_up_s=0.05),
    )
    result = runner.run(
        [ScenarioCfg(id=scenario, params={"T_s": 0.3})],
        [EstimatorCfg(id=method)],
        ScenarioRegistry,
        EstimatorRegistry,
    )
    return result.pairs[0]


@pytest.mark.parametrize("method", METHODS)
def test_smoke_tuning_and_run_accept_the_record(
    method: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = OPTIONAL.get(method)
    if module and importlib.util.find_spec(module) is None:
        pytest.skip(f"{method} needs the optional dependency {module}")

    cls = EstimatorRegistry.get(method)
    # Methods with their own run() keep the whole grid. The others share
    # BaseEstimator.run(), so one candidate is enough to exercise the input.
    if cls.run is BaseEstimator.run:
        spec = cls.tuning_spec()
        one = TuningSpec(
            params=[replace(p, values=[p.default], range=None) for p in spec.params],
            objective=spec.objective,
            method=spec.method,
        )
        monkeypatch.setattr(cls, "tuning_spec", classmethod(lambda _: one))

    pair = _smoke(method, SCENARIO)

    # An input-shape error fails at "configure" or "run". A "metric" failure is a
    # candidate that ran and returned NaN, as some short TFT windows do here.
    assert [f.diagnostic for f in pair.tuning.failures if f.stage != "metric"] == []
    assert pair.tuning.status == "ok"
    assert pair.n_runs == 1
    # Broadcasting an (N, 1) record can also give wrong numbers without raising,
    # so the runner's trace must equal a run on the 1-D channel.
    scenario = ScenarioRegistry.build(SCENARIO, {"T_s": 0.3})
    record = scenario.set_montecarlo_tuning({"seed": 0}).build().v
    estimator = EstimatorRegistry.build(method, pair.best_params or None)
    estimator.reconfigure({"fs": 10_000.0})
    np.testing.assert_array_equal(pair.traces[0].f_hat, estimator.run(record[:, 0]))


# Before #308, LKF returned only NaN and Prony a constant 60 Hz on three
# channels, without raising. Goertzel raised. DDSRF_PLL already read phase a.
@pytest.mark.parametrize("method", ["LKF", "Prony", "Goertzel", "DDSRF_PLL"])
def test_three_channel_record_is_read_on_its_first_channel(method: str) -> None:
    scenario = ScenarioRegistry.build("UnbalancedSag")
    record = scenario.set_montecarlo_tuning({"seed": 0}).build().v
    assert record.shape[1] == 3

    trace = TraceRunner().run(scenario, EstimatorRegistry.build(method), seed=0)

    np.testing.assert_array_equal(
        trace.f_hat,
        EstimatorRegistry.build(method).run(record[:, 0]),
    )


@pytest.mark.parametrize(
    ("record", "error"),
    [
        ([0.0, 1.0], TypeError),
        (np.zeros((1, 8)), ValueError),
        (np.zeros((8, 0)), ValueError),
        (np.zeros((8, 1, 1)), ValueError),
    ],
)
def test_unsupported_record_shape_is_rejected(
    record: Any,
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        estimator_voltage(EstimatorRegistry.build("LKF"), record)


class _ThreePhase(BaseEstimator):
    SPEC = EstimatorSpec(
        name="ThreePhaseProbe",
        family="test",
        family_path="test",
        complexity="O(1)",
        latency_type="causal",
        is_three_phase=True,
    )

    def reset(self) -> None:
        self.shapes: set[tuple[int, ...]] = set()

    def update(self, voltage: Any, timestamp: float = 0.0) -> EstimatorOutput:
        self.shapes.add(np.shape(voltage))
        return EstimatorOutput(frequency_hz=60.0, valid=True)


def test_three_phase_estimator_keeps_every_channel() -> None:
    scenario = ScenarioRegistry.build("UnbalancedSag")
    record = scenario.build().v
    estimator = _ThreePhase()

    assert estimator_voltage(estimator, record) is record
    TraceRunner().run(scenario, estimator, seed=0)

    assert estimator.shapes == {(3,)}
