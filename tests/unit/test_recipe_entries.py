"""Empty lists and repeated scenarios in benchmark recipes (#347)."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.core.config_models import (
    EstimatorCfg,
    ScenarioCfg,
    scenario_entries,
)
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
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
