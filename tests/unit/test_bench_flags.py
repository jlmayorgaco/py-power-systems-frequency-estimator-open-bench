"""The compatibility CLI shares the study recipe parser and never runs during inspection."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from openfreqbench.cli.recipes import DEFAULT
from openfreqbench.cli.run_bench import bench

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[2]


def test_flags_precedence_and_no_side_effects(tmp_path, monkeypatch):
    target = tmp_path / "env"
    args = ["--suite", str(DEFAULT), "--print-config"]
    monkeypatch.delenv("PFB_SEED", raising=False)
    assert json.loads(runner.invoke(bench, args).output)["master_seed"] == 42
    monkeypatch.setenv("PFB_OUT", str(target))
    monkeypatch.setenv("PFB_SEED", "67")
    env = json.loads(runner.invoke(bench, args).output)
    assert env["master_seed"] == 67 and env["output"] == str(target)
    override = tmp_path / "flags"
    flags = ["--out", str(override), "--seed", "0", "--profiles", "-vv"]
    actual = json.loads(runner.invoke(bench, [*args, *flags]).output)
    assert (
        actual["master_seed"] == 0
        and actual["output"] == str(override)
        and actual["profiles"]
    )
    assert actual["evaluations"] == 6
    assert actual["methods"] and actual["scenario"]
    assert (
        json.loads(runner.invoke(bench, [*args[:-1], "--dry-run", *flags]).output)
        == actual
    )
    assert not target.exists() and not override.exists()
    assert (
        runner.invoke(bench, ["--suite", str(DEFAULT), "--check-only"]).exit_code == 0
    )
    budget = ROOT / "examples/suites/suite_pass.yaml"
    assert (
        "Validated budget"
        in runner.invoke(bench, ["--suite", str(budget), "--check-only"]).output
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        DEFAULT.read_text(encoding="utf8") + "extra_field: true\n",
        encoding="utf8",
    )
    rejected = runner.invoke(bench, ["--suite", str(bad), "--check-only"])
    assert rejected.exit_code == 2 and "extra_field" in rejected.output
    assert runner.invoke(bench, ["--suite", str(tmp_path / "none.yaml")]).exit_code == 4
    assert runner.invoke(bench, []).exit_code == 2
    assert runner.invoke(bench, ["--version"]).exit_code == 0


@pytest.mark.parametrize("shell", ["bash", "zsh", "fish"])
def test_complete(shell):
    result = runner.invoke(
        bench,
        ["completion", "--shell", shell],
        prog_name="run_bench",
    )
    assert result.exit_code == 0 and "run_bench" in result.output


@pytest.mark.parametrize(
    ("failure", "code"),
    [(RuntimeError("stop"), 3), (OSError("disk"), 4), (Exception("unknown"), 1)],
)
def test_exit_codes_and_trace_visibility(monkeypatch, failure, code):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr("openfreqbench.runners.study.run_study", fail)
    for verbosity in ([], ["-v"], ["-vv"]):
        result = runner.invoke(bench, ["--suite", str(DEFAULT), *verbosity])
        assert result.exit_code == code
        assert ("Traceback" in result.output) == (verbosity == ["-vv"])


def test_ci_verbose_progress_reports_success_without_control_sequences(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("CI", "1")

    def run(plan, output, *, library, profiles, on_evaluation):
        for method in plan.methods:
            on_evaluation(method.id, plan.seeds[0])
        return output

    monkeypatch.setattr("openfreqbench.runners.study.run_study", run)
    result = runner.invoke(
        bench,
        [
            "--suite",
            str(DEFAULT),
            "--runs",
            "1",
            "--out",
            str(tmp_path / "check"),
            "-v",
        ],
    )
    assert result.exit_code == 0, result.output
    assert result.output.count("completed") == 2 and "\x1b" not in result.output
    assert "ZeroCrossing" in result.output and "EKF_Freq" in result.output
