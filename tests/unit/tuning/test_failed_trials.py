"""A grid value that cannot be configured or run is a recorded failed trial (#303)."""

from __future__ import annotations

import math
import pickle
from typing import Any, ClassVar

import numpy as np
import pytest

from openfreqbench.cli.commands.smoke import _build_pair_report
from openfreqbench.core.config_models import EstimatorCfg, ScenarioCfg
from openfreqbench.core.registry import ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner, _grid_search
from openfreqbench.tuning.grid_search import TuningRunner
from openfreqbench.tuning.models import NoValidTrialError

SCENARIO = "G1_E1_1_Pure_60Hz"


class _Dummy(BaseEstimator):
    """Outputs 60 + offset. Listed offsets raise, or give NaN, in one phase."""

    SPEC = EstimatorSpec(
        name="Dummy",
        family="test",
        family_path="test",
        complexity="O(1)",
        latency_type="causal",
    )
    bad_configure: ClassVar[tuple[float, ...]] = ()
    bad_update: ClassVar[tuple[float, ...]] = ()
    nan_output: ClassVar[tuple[float, ...]] = ()

    @classmethod
    def default_config(cls) -> dict[str, Any]:
        return {"fs": 10_000.0, "offset": 5.0}

    @classmethod
    def tuning_spec(cls) -> TuningSpec:
        return TuningSpec(
            params=[
                TuningParam(
                    name="offset",
                    default=5.0,
                    type="float",
                    values=[1.0, 0.0, 2.0],
                ),
            ],
        )

    def reset(self) -> None:
        if self._config["offset"] in self.bad_configure:
            raise ValueError(f"offset {self._config['offset']} cannot be configured")

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        offset = self._config["offset"]
        if offset in self.bad_update:
            raise RuntimeError(f"offset {offset} broke in update")
        value = float("nan") if offset in self.nan_output else 60.0 + offset
        return EstimatorOutput(frequency_hz=value, valid=True)


def _variant(**bad: tuple[float, ...]) -> type[_Dummy]:
    return type("_Variant", (_Dummy,), bad)


# The best offset (0.0) is the one that fails, so the winner must be the next one.
CASES = [
    ("bad_configure", "configure", "ValueError", "offset 0.0 cannot be configured"),
    ("bad_update", "run", "RuntimeError", "offset 0.0 broke in update"),
    ("nan_output", "metric", "ValueError", None),
]


def _signal() -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    return np.zeros(200), np.full(200, 60.0)


def _search(estimator: BaseEstimator, scenario_id: str = SCENARIO, seeds: int = 2):
    from openfreqbench.metrics.frequency import MetricConfig

    return _grid_search(
        scenario=ScenarioRegistry.build(scenario_id, None),
        estimator=estimator,
        n_eval_seeds=seeds,
        seed_start=0,
        cfg=MetricConfig(fs_hz=10_000.0),
        perturb_specs={},
    )


@pytest.mark.parametrize(("attr", "stage", "error_type", "message"), CASES)
def test_tuning_runner_records_failure_and_continues(
    attr: str,
    stage: str,
    error_type: str,
    message: str | None,
) -> None:
    estimator = _variant(**{attr: (0.0,)})()
    outcome = TuningRunner().run(estimator, *_signal())
    best_params, best_score = outcome

    assert best_params == {"offset": 1.0}
    assert best_score == pytest.approx(1.0)
    assert estimator._params["offset"] == 1.0
    assert outcome.n_failed_trials == 1
    failure = outcome.failures[0]
    assert (failure.parameters, failure.stage) == ({"offset": 0.0}, stage)
    assert failure.error_type == error_type
    if message:
        assert failure.diagnostic == message
    assert pickle.loads(pickle.dumps(outcome)).failures == outcome.failures


@pytest.mark.parametrize(("attr", "stage", "error_type", "message"), CASES)
def test_smoke_grid_search_records_failure_and_continues(
    attr: str,
    stage: str,
    error_type: str,
    message: str | None,
) -> None:
    result = _search(_variant(**{attr: (0.0,)})())

    assert result.status == "ok"
    assert result.best_params == {"offset": 1.0}
    assert result.best_score == pytest.approx(1.0)
    assert (result.n_candidates, result.n_failed_trials) == (3, 1)
    failure = result.failures[0]
    assert (failure.parameters, failure.stage) == ({"offset": 0.0}, stage)
    assert failure.error_type == error_type
    assert failure.seed == (None if stage == "configure" else 0)
    if message:
        assert failure.diagnostic == message


def test_tuning_runner_raises_when_every_trial_fails() -> None:
    estimator = _variant(bad_update=(0.0, 1.0, 2.0))()
    with pytest.raises(NoValidTrialError, match="broke in update") as caught:
        TuningRunner().run(estimator, *_signal())
    assert len(caught.value.failures) == 3
    assert estimator._params["offset"] == 5.0


def test_smoke_grid_search_reports_no_result_when_every_trial_fails() -> None:
    estimator = _variant(bad_configure=(0.0, 1.0, 2.0))()
    result = _search(estimator)

    assert result.status == "no_result"
    assert result.best_params == {}
    assert math.isnan(result.best_score)
    assert result.n_failed_trials == 3
    assert estimator._params["offset"] == 5.0


@pytest.mark.parametrize("bad", [(0.0,), (0.0, 1.0, 2.0)])
def test_smoke_runner_report_counts_failed_trials(bad: tuple[float, ...]) -> None:
    cls = _variant(bad_update=bad)

    class _Registry:
        @staticmethod
        def build(method_id: str, params: dict[str, Any] | None) -> BaseEstimator:
            return cls(params)

    result = SmokeBenchmarkRunner(n_runs=2, n_tune_eval=1).run(
        [ScenarioCfg(id=SCENARIO)],
        [EstimatorCfg(id="Dummy")],
        ScenarioRegistry,
        _Registry,  # type: ignore[arg-type]
    )
    pair = result.pairs[0]
    report = _build_pair_report(pair, 2, 0, "T")

    assert report["tuning"]["n_failed_trials"] == len(bad)
    assert report["tuning"]["failures"][0]["stage"] == "run"
    expected_runs = 0 if len(bad) == 3 else 2
    assert (pair.n_runs, report["n_runs"]) == (expected_runs, expected_runs)


def test_failure_free_report_has_no_new_keys() -> None:
    result = _search(_Dummy())
    assert (result.status, result.failures) == ("ok", ())
    assert result.best_params == {"offset": 0.0}
