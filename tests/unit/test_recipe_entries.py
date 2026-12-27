"""Empty lists and repeated scenarios in benchmark recipes (#347)."""

import json
from pathlib import Path

import pytest
from rich.console import Console
from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.cli.commands import smoke
from openfreqbench.core.config_models import (
    EstimatorCfg,
    ScenarioCfg,
    scenario_entries,
)
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.plotting import suite_plots
from openfreqbench.runners.scenario_method_runner import ScenarioMethodRunner
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner

NOISE = "G1_E2_Gaussian_Noise"
TONE = "G1_E1_1_Pure_60Hz"
EST = "ZeroCrossing"


def _noise(sigma: float) -> dict:
    return {"id": NOISE, "params": {"T_s": 0.3, "noise_sigma": sigma}}


def _recipe(tmp_path: Path, scenarios: list, estimators: list) -> Path:
    path = tmp_path / "recipe.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "benchmark": {"name": "entries", "n_runs": 1, "n_tune_eval": 1},
                "scenarios": scenarios,
                "estimators": [{"id": name} for name in estimators],
            },
        ),
        encoding="utf-8",
    )
    return path


def _cli(*args: object):
    return CliRunner().invoke(app, [str(a) for a in args])


def _files(root: Path, pattern: str) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.glob(pattern))


def _smoke(tmp_path: Path, scenarios: list) -> Path:
    """Run ``ofb smoke`` and return its timestamped run directory."""
    out = tmp_path / "out"
    recipe = _recipe(tmp_path, scenarios, [EST])
    result = _cli("smoke", recipe, "-o", out, "--no-plots")
    assert result.exit_code == 0, result.output
    (run_dir,) = (out / "entries").iterdir()
    return run_dir


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("scenarios", "estimators", "empty"),
    [
        ([], [EST], ["scenarios"]),
        ([{"id": TONE}], [], ["estimators"]),
        ([], [], ["scenarios", "estimators"]),
    ],
)
@pytest.mark.parametrize("extra", [(), ("--dry-run",)])
def test_empty_list_fails_before_anything_is_written(
    tmp_path,
    scenarios,
    estimators,
    empty,
    extra,
):
    out = tmp_path / "out"
    recipe = _recipe(tmp_path, scenarios, estimators)
    result = _cli("smoke", recipe, "-o", out, *extra)

    assert result.exit_code == 1, result.output
    for kind in empty:
        assert f"the {kind} list is empty" in result.output
    assert not out.exists()


@pytest.mark.parametrize(
    ("scenarios", "estimators"),
    [([], [EST]), ([TONE], []), ([], [])],
)
def test_runner_rejects_empty_lists(scenarios, estimators):
    with pytest.raises(ValueError, match="at least one scenario"):
        SmokeBenchmarkRunner(n_runs=1, n_tune_eval=1).run(
            [ScenarioCfg(id=name) for name in scenarios],
            [EstimatorCfg(id=name) for name in estimators],
            ScenarioRegistry,
            EstimatorRegistry,
        )


def test_entry_names_depend_on_parameters_not_on_order():
    low, high = ScenarioCfg(**_noise(0.01)), ScenarioCfg(**_noise(0.1))
    perturbed = ScenarioCfg(
        **_noise(0.01),
        mc_perturbations={"noise_sigma": {"scale": 0.1}},
    )
    tone = ScenarioCfg(id=TONE)

    names = scenario_entries([low, high, perturbed, tone])

    assert names[3] == TONE
    assert len(set(names)) == 4
    assert all(name.startswith(f"{NOISE}__") for name in names[:3])
    assert scenario_entries([tone, perturbed, high, low]) == names[::-1]
    # Nothing to tell apart: a single entry, or the same entry twice.
    assert scenario_entries([low]) == [NOISE]
    assert scenario_entries([low, low]) == [NOISE, NOISE]


def test_smoke_paths_without_repeats_are_unchanged(tmp_path):
    run_dir = _smoke(tmp_path, [_noise(0.01), {"id": TONE, "params": {"T_s": 0.3}}])

    assert _files(run_dir, "*/**/*.json") == [
        f"raw/{TONE}/{EST}/seed_0000.json",
        f"raw/{NOISE}/{EST}/seed_0000.json",
        f"reports/{TONE}/{EST}/report.json",
        f"reports/{NOISE}/{EST}/report.json",
        "reports/summary.json",
    ]
    report = _json(run_dir / "reports" / NOISE / EST / "report.json")
    assert "scenario_entry" not in report
    assert "scenario_params" not in report


def test_smoke_keeps_one_report_per_parameter_set(tmp_path):
    scenarios = [_noise(0.01), _noise(0.1)]
    names = scenario_entries([ScenarioCfg(**s) for s in scenarios])
    run_dir = _smoke(tmp_path, scenarios)

    reports = [_json(run_dir / "reports" / n / EST / "report.json") for n in names]
    assert [r["scenario_id"] for r in reports] == [NOISE, NOISE]
    assert [r["scenario_entry"] for r in reports] == names
    assert [r["scenario_params"]["noise_sigma"] for r in reports] == [0.01, 0.1]
    low, high = (r["aggregated"]["RMSE_HZ"]["mean"] for r in reports)
    assert low != high
    assert len(_files(run_dir, f"raw/*/{EST}/seed_0000.json")) == 2
    summary = _json(run_dir / "reports" / "summary.json")
    assert summary["scenarios"] == names
    assert [p["scenario_entry"] for p in summary["pairs"]] == names


def test_smoke_figures_accept_repeated_scenarios(tmp_path):
    out = tmp_path / "out"
    recipe = _recipe(tmp_path, [_noise(0.01), _noise(0.1)], [EST])
    result = _cli("smoke", recipe, "-o", out)

    assert result.exit_code == 0, result.output
    assert "error" not in result.output.lower()
    assert len(_files(out, "entries/*/figures/*.png")) == 4


def test_run_resumes_checkpoint_without_repeats(tmp_path):
    out = tmp_path / "out"
    recipe = _recipe(tmp_path, [_noise(0.01)], [EST])
    assert _cli("run", recipe, "-o", out).exit_code == 0
    state = _json(out / ".ofb_checkpoint.json")

    # The key and directory of earlier releases. `ofb run` names the directory
    # after the built scenario, which adds the noise level for this one.
    assert list(state["completed"]) == [f"{EST}::{NOISE}"]
    (report,) = _files(out, f"{NOISE}_1pct/{EST}/*_report.json")
    assert "scenario_entry" not in _json(out / report)

    result = _cli("run", recipe, "-o", out, "--resume")
    assert result.exit_code == 0, result.output
    assert "Skipping (checkpoint)" in result.output
    assert _json(out / ".ofb_checkpoint.json")["completed"] == state["completed"]


def test_run_tracks_each_parameter_set(tmp_path):
    out = tmp_path / "out"
    scenarios = [_noise(0.01), _noise(0.1)]
    names = scenario_entries([ScenarioCfg(**s) for s in scenarios])
    recipe = _recipe(tmp_path, scenarios, [EST])
    assert _cli("run", recipe, "-o", out).exit_code == 0

    completed = _json(out / ".ofb_checkpoint.json")["completed"]
    assert sorted(completed) == sorted(f"{EST}::{n}" for n in names)
    for name in names:
        (report,) = _files(out, f"{name}/{EST}/*_report.json")
        assert _json(out / report)["scenario_entry"] == name

    analysis = tmp_path / "analysis.md"
    assert _cli("analyze", out, "-o", analysis).exit_code == 0
    assert all(f"| 1 | {n} |" in analysis.read_text("utf-8") for n in names)


def test_run_repeats_a_pair_whose_parameters_an_old_checkpoint_cannot_name(
    tmp_path,
):
    out = tmp_path / "out"
    assert (
        _cli("run", _recipe(tmp_path, [_noise(0.01)], [EST]), "-o", out).exit_code == 0
    )

    both = _recipe(tmp_path, [_noise(0.01), _noise(0.1)], [EST])
    result = _cli("run", both, "-o", out, "--resume")

    assert result.exit_code == 0, result.output
    assert "Skipping (checkpoint)" not in result.output
    assert len(_json(out / ".ofb_checkpoint.json")["completed"]) == 3


PERTURBED = {"noise_sigma": {"mode": "rel", "scale": 0.2}}
PAIR = [_noise(0.01), _noise(0.1)]


def _names(scenarios: list, **kwargs: bool) -> list[str]:
    return scenario_entries([ScenarioCfg(**s) for s in scenarios], **kwargs)


def _break_estimator(monkeypatch) -> None:
    def _raise(*args: object, **kwargs: object):
        raise RuntimeError("broken for the test")

    monkeypatch.setattr(EstimatorRegistry.get(EST), "run", _raise)


def _result(scenarios: list):
    return SmokeBenchmarkRunner(n_runs=1, n_tune_eval=1).run(
        [ScenarioCfg(**s) for s in scenarios],
        [EstimatorCfg(id=EST)],
        ScenarioRegistry,
        EstimatorRegistry,
    )


def test_entry_names_ignore_the_order_of_parameter_keys():
    reordered = {"id": NOISE, "params": {"noise_sigma": 0.01, "T_s": 0.3}}
    first, second, _ = _names([_noise(0.01), reordered, _noise(0.1)])
    assert first == second


def test_result_lookups_use_the_entry_name(monkeypatch):
    names = _names(PAIR)
    result = _result(PAIR)

    for name, sigma in zip(names, (0.01, 0.1)):
        assert result.get_pair(name, EST).scenario_params["noise_sigma"] == sigma
    assert result.get_pair(NOISE, EST) is None
    assert sorted(result.metric_grid("RMSE_HZ")) == sorted((n, EST) for n in names)

    console = Console(record=True, width=250)
    monkeypatch.setattr(smoke, "console", console)
    smoke._print_table(result)
    table = console.export_text()
    assert all(name in table for name in names)


def test_smoke_figures_get_one_waveform_per_entry(tmp_path, monkeypatch):
    seen = {}

    def _grid(grid_data, scenario_ids, estimator_ids, path):
        seen.update(grid=grid_data, ids=scenario_ids)
        return path

    def _overview(data, path):
        seen.update(overview=[d["id"] for d in data])
        return path

    monkeypatch.setattr(suite_plots, "plot_benchmark_grid", _grid)
    monkeypatch.setattr(suite_plots, "plot_scenario_overview", _overview)
    recipe = _recipe(tmp_path, PAIR, [EST])
    result = _cli("smoke", recipe, "-o", tmp_path / "out")

    assert result.exit_code == 0, result.output
    assert seen["ids"] == seen["overview"] == _names(PAIR)
    (low,), (high,) = seen["grid"]
    assert low is not None and high is not None
    assert low["rmse_mean"] != high["rmse_mean"]


def test_smoke_keeps_failed_entries_apart(tmp_path, monkeypatch):
    _break_estimator(monkeypatch)
    out = tmp_path / "out"
    result = _cli("smoke", _recipe(tmp_path, PAIR, [EST]), "-o", out, "--no-plots")

    assert result.exit_code == 1, result.output
    (run_dir,) = (out / "entries").iterdir()
    for name in _names(PAIR):
        assert f"{name} x {EST}: " in result.output
        report = _json(run_dir / "reports" / name / EST / "report.json")
        assert report["scenario_entry"] == name
        assert report["tuning"]["status"] == "no_result"


@pytest.mark.parametrize("stage", ["build", "run"])
def test_run_records_each_failed_entry(tmp_path, monkeypatch, stage):
    def _raise(*args: object, **kwargs: object):
        raise KeyError("broken for the test")

    if stage == "build":
        monkeypatch.setattr(EstimatorRegistry, "build", _raise)
    else:
        monkeypatch.setattr(ScenarioMethodRunner, "run", _raise)
    out = tmp_path / "out"
    result = _cli("run", _recipe(tmp_path, PAIR, [EST]), "-o", out)

    assert result.exit_code == 1, result.output
    failed = _json(out / ".ofb_checkpoint.json")["failed"]
    assert sorted(failed) == sorted(f"{EST}::{n}" for n in _names(PAIR))


def test_run_marks_the_entry_in_progress(tmp_path, monkeypatch):
    out = tmp_path / "out"
    seen = []
    original = ScenarioMethodRunner.run

    def _spy(self, scenario, estimator):
        seen.append(_json(out / ".ofb_checkpoint.json")["in_progress"]["pair"])
        return original(self, scenario, estimator)

    monkeypatch.setattr(ScenarioMethodRunner, "run", _spy)
    assert _cli("run", _recipe(tmp_path, PAIR, [EST]), "-o", out).exit_code == 0
    assert seen == [f"{EST}::{n}" for n in _names(PAIR)]


def test_run_writes_plots_beside_the_report_of_the_entry(tmp_path):
    out = tmp_path / "out"
    result = _cli("run", _recipe(tmp_path, PAIR, [EST]), "-o", out, "--plots")

    assert result.exit_code == 0, result.output
    for name in _names(PAIR):
        assert _files(out, f"{name}/{EST}/plots/*.png")
    assert not (out / f"{NOISE}_1pct").exists()
    assert not (out / f"{NOISE}_10pct").exists()


def test_smoke_reports_say_which_perturbations_differ(tmp_path):
    scenarios = [_noise(0.01), {**_noise(0.01), "mc_perturbations": PERTURBED}]
    names = _names(scenarios)
    run_dir = _smoke(tmp_path, scenarios)

    reports = [_json(run_dir / "reports" / n / EST / "report.json") for n in names]
    assert [r["mc_perturbations"] for r in reports] == [{}, PERTURBED]
    assert [r["schema_version"] for r in reports] == ["2.3", "2.3"]
    summary = _json(run_dir / "reports" / "summary.json")
    assert [p["mc_perturbations"] for p in summary["pairs"]] == [{}, PERTURBED]
    assert summary["schema_version"] == "2.3"


def test_schema_version_without_repeats_is_unchanged(tmp_path):
    run_dir = _smoke(tmp_path, [_noise(0.01)])

    assert _json(run_dir / "reports" / "summary.json")["schema_version"] == "2.0"


def test_run_treats_perturbation_only_variants_as_one_entry(tmp_path):
    out = tmp_path / "out"
    scenarios = [_noise(0.01), {**_noise(0.01), "mc_perturbations": PERTURBED}]
    assert _cli("run", _recipe(tmp_path, scenarios, [EST]), "-o", out).exit_code == 0

    completed = _json(out / ".ofb_checkpoint.json")["completed"]
    assert list(completed) == [f"{EST}::{NOISE}"]
    assert [p.name for p in out.iterdir() if p.is_dir()] == [f"{NOISE}_1pct"]


def test_run_names_entries_from_params_only(tmp_path):
    scenarios = [_noise(0.01), {**_noise(0.1), "mc_perturbations": PERTURBED}]
    names = _names(scenarios, perturbed=False)
    assert names == _names(PAIR) != _names(scenarios)

    out = tmp_path / "out"
    assert _cli("run", _recipe(tmp_path, scenarios, [EST]), "-o", out).exit_code == 0
    completed = _json(out / ".ofb_checkpoint.json")["completed"]
    assert sorted(completed) == sorted(f"{EST}::{n}" for n in names)


@pytest.mark.parametrize("command", ["smoke", "run"])
def test_startup_prints_what_each_hash_stands_for(tmp_path, command):
    recipe = _recipe(tmp_path, [*PAIR, {"id": TONE}], [EST])
    result = _cli(command, recipe, "-o", tmp_path / "out", "--dry-run")

    assert result.exit_code == 0, result.output
    for name, sigma in zip(_names(PAIR), (0.01, 0.1)):
        line = f"{name}: params={{'T_s': 0.3, 'noise_sigma': {sigma}}}"
        assert result.output.count(line) == 1
    assert f"{TONE}: params" not in result.output


@pytest.mark.parametrize("old", ["completed", "failed"])
def test_status_ignores_the_plain_record_of_a_repeated_scenario(
    tmp_path,
    monkeypatch,
    old,
):
    out = tmp_path / "out"
    single = _recipe(tmp_path, [_noise(0.01)], [EST])
    with monkeypatch.context() as patch:
        if old == "failed":
            _break_estimator(patch)
        _cli("run", single, "-o", out)
    both = _recipe(tmp_path, PAIR, [EST])
    assert _cli("run", both, "-o", out, "--resume").exit_code == 0

    result = _cli("run", both, "-o", out, "--status")

    assert "2/2 pairs completed" in result.output
    assert "Failed" not in result.output
    # The record itself is kept.
    assert f"{EST}::{NOISE}" in _json(out / ".ofb_checkpoint.json")[old]
