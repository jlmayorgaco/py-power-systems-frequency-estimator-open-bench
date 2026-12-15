"""Exercise the optional tuner using an in-process trial and the real trace runner."""

from types import SimpleNamespace

import pytest

from openfreqbench.core.config_models import BenchmarkConfig
from openfreqbench.estimators.common.types import TuningParam, TuningSpec
from openfreqbench.tuning import optuna_tuner


def test_tuner_executes_a_generated_grid_and_declared_seed(
    monkeypatch,
    pure_60hz_scenario,
    zero_crossing_estimator,
):
    scores = []
    seen = []
    actual = optuna_tuner.TraceRunner.run

    def observe(self, scenario, estimator, seed):
        seen.append(seed)
        return actual(self, scenario, estimator, seed)

    def optimize(objective, **_):
        trial = SimpleNamespace(suggest_int=lambda name, lower, upper: lower)
        scores.append(objective(trial))

    cls = type(zero_crossing_estimator)
    monkeypatch.setattr(
        cls,
        "tuning_spec",
        classmethod(
            lambda cls: TuningSpec(
                params=[
                    TuningParam("filter_win", 3, "int", range=(3, 7, 3)),
                ],
            ),
        ),
    )
    study = SimpleNamespace(optimize=optimize, best_params={"filter_win": 3})
    monkeypatch.setattr(optuna_tuner, "HAS_OPTUNA", True)
    monkeypatch.setattr(
        optuna_tuner,
        "optuna",
        SimpleNamespace(create_study=lambda **kwargs: study),
        raising=False,
    )
    monkeypatch.setattr(optuna_tuner.TraceRunner, "run", observe)
    cfg = BenchmarkConfig()
    cfg.benchmark.seed_start = 23
    result = optuna_tuner.OptunaTuner(1).tune_estimator(cls, [pure_60hz_scenario], cfg)
    assert seen == [23] and result["filter_win"] == 3
    assert 0 <= scores[0] < 1


def test_unavailable_optional_tuner_keeps_defaults(
    monkeypatch,
    zero_crossing_estimator,
):
    monkeypatch.setattr(optuna_tuner, "HAS_OPTUNA", False)
    cls = type(zero_crossing_estimator)
    assert (
        optuna_tuner.OptunaTuner(1).tune_estimator(cls, [], BenchmarkConfig())
        == cls.default_config()
    )
    with pytest.raises(ValueError):
        BenchmarkConfig.model_validate({"benchmark": {"n_runs": 0}})
