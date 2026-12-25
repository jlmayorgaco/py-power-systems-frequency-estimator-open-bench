"""A grid value that cannot be configured or run is a recorded failed trial (#303)."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import pickle
from typing import Any, ClassVar

import numpy as np
import pytest
import typer
from typer.testing import CliRunner

from openfreqbench.cli.commands.smoke import _build_pair_report, smoke_cmd
from openfreqbench.core.config_models import EstimatorCfg, ScenarioCfg
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.base import BaseEstimator
from openfreqbench.estimators.common.types import (
    EstimatorOutput,
    EstimatorSpec,
    TuningParam,
    TuningSpec,
)
from openfreqbench.metrics.frequency import MetricConfig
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
        def get(method_id: str) -> type[BaseEstimator]:
            return cls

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


def _scenario(**overrides: Any) -> Any:
    scenario = ScenarioRegistry.build(SCENARIO, None)
    for name, value in overrides.items():
        setattr(scenario, name, value)
    return scenario


def test_candidate_failing_on_one_seed_is_disqualified() -> None:
    """Offset 0.0 wins on seed 0 and raises on seed 1, so it cannot be chosen."""

    class _SecondRunFails(_Dummy):
        runs: ClassVar[int] = 0

        def run(self, v_array: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
            if self._config["offset"] == 0.0:
                type(self).runs += 1
                if type(self).runs == 2:
                    raise RuntimeError("seed 1 broke")
            return super().run(v_array)

    result = _search(_SecondRunFails())

    assert result.best_params == {"offset": 1.0}
    assert result.n_failed_trials == 1
    assert (result.failures[0].parameters, result.failures[0].seed) == (
        {"offset": 0.0},
        1,
    )


def _run_search(scenario: Any, estimator: BaseEstimator, warm_up_s: float = 0.1):
    return _grid_search(
        scenario=scenario,
        estimator=estimator,
        n_eval_seeds=2,
        seed_start=0,
        cfg=MetricConfig(fs_hz=10_000.0, warm_up_s=warm_up_s),
        perturb_specs={},
    )


def test_scenario_failure_on_seed_one_is_not_an_estimator_failure() -> None:
    scenario = _scenario()
    build = scenario.build
    calls = []

    def _fails_on_seed_one() -> Any:
        calls.append(None)
        if len(calls) == 2:
            raise OSError("record unavailable")
        return build()

    scenario.build = _fails_on_seed_one
    estimator = _Dummy()
    result = _run_search(scenario, estimator)

    assert (result.status, result.best_params, result.failures) == (
        "scenario_failed",
        {},
        (),
    )
    assert result.error is not None
    assert (result.error.stage, result.error.seed) == ("build", 1)
    assert result.error.diagnostic == "record unavailable"
    assert estimator._params["offset"] == 5.0


def test_no_samples_after_warm_up_is_reported_as_no_window() -> None:
    estimator = _Dummy()
    result = _run_search(_scenario(), estimator, warm_up_s=100.0)

    assert (result.status, result.best_params, result.failures) == (
        "no_window",
        {},
        (),
    )
    assert result.error is not None
    assert result.error.stage == "window"
    assert estimator._params["offset"] == 5.0


def test_tuning_runner_rejects_a_record_too_short_to_score() -> None:
    with pytest.raises(ValueError, match="too short"):
        TuningRunner().run(_Dummy(), np.zeros(10), np.full(10, 60.0))


def test_empty_grid_is_explicit() -> None:
    class _Empty(_Dummy):
        @classmethod
        def tuning_spec(cls) -> TuningSpec:
            return TuningSpec(
                params=[
                    TuningParam(name="offset", default=5.0, type="float", values=[]),
                ],
            )

    with pytest.raises(NoValidTrialError, match="grid is empty"):
        TuningRunner().run(_Empty(), *_signal())
    result = _search(_Empty())
    assert result.status == "no_result"
    assert result.error is not None
    assert result.error.diagnostic == "Tuning grid is empty"


def test_no_valid_trial_error_survives_pickle_and_copy() -> None:
    with pytest.raises(NoValidTrialError) as caught:
        TuningRunner().run(_variant(bad_update=(0.0, 1.0, 2.0))(), *_signal())
    error = caught.value
    for clone in (pickle.loads(pickle.dumps(error)), copy.deepcopy(error)):
        assert str(clone) == str(error)
        assert clone.failures == error.failures


def _strict_json(path: Path) -> dict[str, Any]:
    def _reject(token: str) -> None:
        raise AssertionError(f"{path.name} holds non-JSON constant {token}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject)


@pytest.mark.parametrize(
    ("methods", "exit_code", "headline", "version"),
    [
        (("Good",), 0, "Smoke complete", "2.0"),
        (("Partial",), 0, "Smoke complete", "2.1"),
        (("Good", "Broken"), 3, "Smoke incomplete", "2.1"),
        (("Broken",), 1, "Smoke failed", "2.1"),
    ],
)
def test_smoke_command_exit_code_and_report_schema(
    methods: tuple[str, ...],
    exit_code: int,
    headline: str,
    version: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    classes = {
        "Good": _Dummy,
        "Partial": _variant(bad_update=(0.0,)),
        "Broken": _variant(bad_update=(0.0, 1.0, 2.0)),
    }
    monkeypatch.setattr(
        EstimatorRegistry,
        "build",
        classmethod(lambda _cls, method_id, params=None: classes[method_id](params)),
    )
    monkeypatch.setattr(
        EstimatorRegistry,
        "get",
        classmethod(lambda _cls, method_id: classes[method_id]),
    )
    monkeypatch.setattr(
        EstimatorRegistry,
        "list_names",
        classmethod(lambda _cls: sorted(classes)),
    )
    config = tmp_path / "smoke.yaml"
    estimators = ", ".join(f"{{id: {m}}}" for m in methods)
    config.write_text(
        "benchmark: {name: t, n_runs: 1, n_tune_eval: 1}\n"
        f"scenarios: [{{id: {SCENARIO}}}]\n"
        f"estimators: [{estimators}]\n",
        encoding="utf-8",
    )
    app = typer.Typer()
    app.command()(smoke_cmd)
    run = CliRunner().invoke(
        app,
        [str(config), "--output", str(tmp_path), "--no-plots"],
    )

    assert run.exit_code == exit_code, run.output
    assert headline in run.output
    summary_path = next(tmp_path.rglob("summary.json"))
    assert json.loads(summary_path.read_text(encoding="utf-8"))["schema_version"] == (
        version
    )
    if "Broken" in methods:
        report = _strict_json(next(tmp_path.rglob("Broken/report.json")))
        assert report["schema_version"] == "2.1"
        assert report["tuning"]["status"] == "no_result"
        assert report["tuning"]["best_score_hz"] is None
        assert (report["n_runs"], report["aggregated"]) == (0, {})
        entry = next(
            pair
            for pair in json.loads(summary_path.read_text(encoding="utf-8"))["pairs"]
            if pair["method_id"] == "Broken"
        )
        assert entry["tune_score_hz"] is None
