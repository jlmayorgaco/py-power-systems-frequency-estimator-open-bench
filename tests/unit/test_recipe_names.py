"""Smoke recipes must name registered scenarios and estimators (#315)."""

from pathlib import Path

import pytest
from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.cli.commands.smoke import unknown_names
from openfreqbench.core.config_models import (
    BenchmarkConfig,
    EstimatorCfg,
    ScenarioCfg,
    load_config,
)
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner

SCENARIO = "G1_E1_1_Pure_60Hz"
ESTIMATOR = "ZeroCrossing"
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
# Recipes read by `ofb smoke` and `ofb run` have a `benchmark` block. Paired and
# resource studies under examples/ use other formats and their own loaders.
RECIPES = sorted(
    path
    for path in EXAMPLES.rglob("*.yaml")
    if "benchmark" in yaml.safe_load(path.read_text(encoding="utf-8"))
)


def _recipe(tmp_path: Path, scenarios: list[str], estimators: list[str]) -> Path:
    path = tmp_path / "recipe.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "benchmark": {"name": "names", "n_runs": 2, "n_tune_eval": 1},
                "scenarios": [
                    {"id": name, "params": {"T_s": 0.3}} for name in scenarios
                ],
                "estimators": [{"id": name} for name in estimators],
            },
        ),
        encoding="utf-8",
    )
    return path


def _smoke(recipe: Path, out: Path, *extra: str):
    args = ["smoke", str(recipe), "--output", str(out), "--no-plots", *extra]
    return CliRunner().invoke(app, args)


@pytest.mark.parametrize(
    ("scenarios", "estimators", "messages"),
    [
        (
            [SCENARIO, "G1_E1_Pure_60Hz"],
            [ESTIMATOR],
            ["unknown scenario 'G1_E1_Pure_60Hz'", SCENARIO],
        ),
        (
            [SCENARIO],
            [ESTIMATOR, "BaselinePassthrough"],
            ["unknown estimator 'BaselinePassthrough'", "Baseline_Passthrough"],
        ),
        (
            ["no_such_scenario"],
            ["[red]"],
            ["unknown scenario 'no_such_scenario'", "unknown estimator '[red]'"],
        ),
    ],
)
@pytest.mark.parametrize("extra", [(), ("--dry-run",)])
def test_unknown_names_fail_before_anything_is_written(
    tmp_path,
    scenarios,
    estimators,
    messages,
    extra,
):
    out = tmp_path / "out"
    result = _smoke(_recipe(tmp_path, scenarios, estimators), out, *extra)

    assert result.exit_code == 1, result.output
    for message in messages:
        assert message in result.output
    assert not out.exists()


@pytest.mark.parametrize(
    ("typo", "expected"),
    [("VFF_RLS", "RLS_VFF"), ("ZEROCROSSING", "ZeroCrossing")],
)
def test_hints_ignore_case_and_part_order(typo, expected):
    cfg = BenchmarkConfig(
        scenarios=[ScenarioCfg(id=SCENARIO)],
        estimators=[EstimatorCfg(id=typo)],
    )
    (message,) = unknown_names(cfg)
    assert f"close matches: {expected}" in message


def test_runner_rejects_unknown_names_before_any_pair_runs():
    started: list[str] = []
    with pytest.raises(KeyError, match="nope"):
        SmokeBenchmarkRunner(n_runs=1, n_tune_eval=1).run(
            [ScenarioCfg(id=SCENARIO)],
            [EstimatorCfg(id=ESTIMATOR), EstimatorCfg(id="nope")],
            ScenarioRegistry,
            EstimatorRegistry,
            progress_cb=started.append,
        )
    assert started == []


def test_valid_recipe_runs_every_pair(tmp_path):
    out = tmp_path / "out"
    recipe = _recipe(tmp_path, [SCENARIO], [ESTIMATOR, "Baseline_Passthrough"])
    result = _smoke(recipe, out)

    assert result.exit_code == 0, result.output
    assert len(list(out.glob("names/*/reports/*/*/report.json"))) == 2


@pytest.mark.parametrize("path", RECIPES, ids=lambda p: p.name)
def test_committed_recipe_names_are_registered(path):
    cfg = load_config(path)
    assert cfg.scenarios and cfg.estimators
    assert unknown_names(cfg) == []


@pytest.mark.parametrize("path", RECIPES, ids=lambda p: p.name)
def test_committed_recipe_scenarios_build(path):
    """Validate declared scenario parameters through the real scenario builders."""
    cfg = load_config(path)
    for scenario in cfg.scenarios:
        built = ScenarioRegistry.get(scenario.id)(**scenario.params).build()
        assert built.state.v.ndim == 2
        assert built.state.v.shape[0] == built.state.t.size


def test_q1_recipe_smokes_all_scenarios(tmp_path):
    """Exercise the repaired Q1 parameters through the actual smoke runner."""
    cfg = load_config(EXAMPLES / "q1_benchmark.yaml")
    noise = next(s for s in cfg.scenarios if s.id == "G1_E2_Gaussian_Noise")
    assert noise.params["noise_sigma"] == pytest.approx(10 ** (-40 / 20) / 2**0.5)
    cfg.benchmark.name = "q1_recipe_smoke"
    cfg.benchmark.n_runs = 1
    cfg.benchmark.n_tune_eval = 1
    cfg.benchmark.plots = False
    cfg.estimators = [EstimatorCfg(id="ZeroCrossing")]
    recipe = tmp_path / "q1-smoke.yaml"
    recipe.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    out = tmp_path / "q1-output"

    result = _smoke(recipe, out)

    assert result.exit_code == 0, result.output
    assert len(list(out.glob("q1_recipe_smoke/*/reports/*/*/report.json"))) == len(
        cfg.scenarios,
    )
