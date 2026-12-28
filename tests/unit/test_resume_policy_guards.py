"""Resume must verify estimator settings for each completed pair (#358)."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.runners.policy_defaults import ESTIMATOR_POLICY_DEFAULTS

SCENARIO = "G1_E1_1_Pure_60Hz"
PAIR = f"IpDFT::{SCENARIO}"
CHECKPOINT = ".ofb_checkpoint.json"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _run(out: Path, params: dict, choice: str | None = None) -> str:
    recipe = out.parent / "recipe.yaml"
    config = {
        "benchmark": {"n_runs": 1},
        "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.3}}],
        "estimators": [{"id": "IpDFT", "params": params}, {"id": "ZeroCrossing"}],
    }
    recipe.write_text(yaml.safe_dump(config), encoding="utf-8")
    args = ["run", str(recipe), "-o", str(out)]
    if choice is None:
        args.append("--resume")
    result = CliRunner().invoke(app, args, input=choice)
    assert result.exit_code == 0, result.output
    return result.output


@pytest.mark.parametrize("choice", ["R\n", "P\n"])
def test_interactive_resume_rechecks_ordinary_parameters(tmp_path, choice):
    out = tmp_path / "out"
    _run(out, {"window_size": 1024})
    other = f"ZeroCrossing::{SCENARIO}"
    original = _read(out / CHECKPOINT)["completed"][other]

    _run(out, {"window_size": 512}, choice)

    completed = _read(out / CHECKPOINT)["completed"]
    report = _read(Path(completed[PAIR]["result_file"]))
    assert report["method_params"]["window_size"] == 512
    assert completed[other] == original
    assert _run(out, {"window_size": 512}).count("Skipping (checkpoint)") == 2


def test_resume_rechecks_changed_implicit_policy_default_only(tmp_path, monkeypatch):
    out = tmp_path / "out"
    _run(out, {})
    before = _read(out / CHECKPOINT)["completed"]
    other = f"ZeroCrossing::{SCENARIO}"

    monkeypatch.setitem(
        ESTIMATOR_POLICY_DEFAULTS,
        ("IpDFT", "interpolation_policy"),
        "new-default-v2",
    )
    output = _run(out, {})

    after = _read(out / CHECKPOINT)["completed"]
    assert output.count("Skipping (checkpoint)") == 1
    assert after[other] == before[other]
    assert after[PAIR]["pair_identity"] != before[PAIR]["pair_identity"]


def test_explicit_policy_override_remains_authoritative_on_resume(
    tmp_path,
    monkeypatch,
):
    out = tmp_path / "out"
    params = {"interpolation_policy": "hann-v1"}
    _run(out, params)
    before = _read(out / CHECKPOINT)["completed"]

    monkeypatch.setitem(
        ESTIMATOR_POLICY_DEFAULTS,
        ("IpDFT", "interpolation_policy"),
        "new-default-v2",
    )
    output = _run(out, params)

    after = _read(out / CHECKPOINT)["completed"]
    assert output.count("Skipping (checkpoint)") == 2
    assert after[PAIR] == before[PAIR]


@pytest.mark.parametrize("case", ["matching_hash", "missing_hash", "null_record"])
def test_unverified_completion_cannot_prove_which_policy_ran(tmp_path, case):
    """Old sessions retained their original hash when later runs filled in missing pairs."""
    out = tmp_path / "out"
    policy = {"interpolation_policy": "hann-v1"}
    _run(out, {})
    state = _read(out / CHECKPOINT)
    for key, row in state["completed"].items():
        state["completed"][key] = {
            k: row[k] for k in ("completed_at", "n_mc", "result_file")
        }
    if case == "matching_hash":
        fresh = tmp_path / "fresh"
        _run(fresh, policy)
        state["config_hash"] = _read(fresh / CHECKPOINT)["config_hash"]
    elif case == "missing_hash":
        del state["config_hash"]
    else:
        state["completed"][PAIR] = None
    (out / CHECKPOINT).write_text(json.dumps(state), encoding="utf-8")

    _run(out, policy)

    completed = _read(out / CHECKPOINT)["completed"]
    report = _read(Path(completed[PAIR]["result_file"]))
    assert report["method_params"]["interpolation_policy"] == "hann-v1"


@pytest.mark.parametrize("damage", ["missing", "replaced"])
def test_resume_recomputes_if_the_report_is_unverified(tmp_path, damage):
    out = tmp_path / "out"
    policy = {"interpolation_policy": "hann-v1"}
    _run(out, {})
    original = _read(out / CHECKPOINT)["completed"][PAIR]
    stale_report = Path(original["result_file"]).read_bytes()
    _run(out, policy)
    current = _read(out / CHECKPOINT)["completed"][PAIR]
    saved = Path(current["result_file"])
    if damage == "replaced":
        saved.write_bytes(stale_report)
    else:
        saved.unlink()

    _run(out, policy)

    completed = _read(out / CHECKPOINT)["completed"]
    report = _read(Path(completed[PAIR]["result_file"]))
    assert report["method_params"]["interpolation_policy"] == "hann-v1"


@pytest.mark.parametrize("inspect", ["status", "list"])
def test_inspecting_an_incompatible_recipe_preserves_existing_checkpoint(
    tmp_path,
    inspect,
):
    out = tmp_path / "out"
    _run(out, {})
    before = (out / CHECKPOINT).read_bytes()
    recipe = tmp_path / "recipe.yaml"
    cfg = yaml.safe_load(recipe.read_text(encoding="utf8"))
    cfg["estimators"][0]["params"] = {"interpolation_policy": "hann-v1"}
    recipe.write_text(yaml.safe_dump(cfg), encoding="utf8")
    args = ["run", str(recipe), "-o", str(out)]
    if inspect == "status":
        args.append("--status")
    result = CliRunner().invoke(app, args, input="L\n")
    assert result.exit_code == 0, result.output
    assert "1/2 pairs completed" in result.output
    assert (out / CHECKPOINT).read_bytes() == before
    assert _run(out, {}).count("Skipping (checkpoint)") == 2
