"""A plan resolves before allocating signals or instantiating an estimator."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
import yaml

from openfreqbench.io.recipes import load_recipe
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

RECIPE = Path(__file__).resolve().parents[3] / "examples/paired_ibr.yaml"


def test_resolve_stable_immutable_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(
        IbrFaultV1,
        "build",
        lambda *_: pytest.fail("unexpected signal"),
    )
    plan = load_recipe(RECIPE)
    assert (plan.engine, plan.workers, plan.evaluations, plan.rows) == (
        "python",
        1,
        6,
        18,
    )
    assert len(set(plan.seeds)) == 3
    assert dict(plan.methods[1].parameters)["q_omega"] == 1
    assert dict(plan.parameters)["ramp_duration_s"] == 1
    other = tmp_path / "new.yaml"
    other.write_text(
        yaml.safe_dump(yaml.safe_load(RECIPE.read_text())),
        encoding="utf-8",
    )
    assert plan == load_recipe(other)
    with pytest.raises(FrozenInstanceError):
        plan.workers = 7


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("runs: 3", "runs: true"),
        ("runs: 3", "runs: 0"),
        ("runs: 3", "runs: 2\nruns: 1"),
        ("schema_version: 1", "schema_version: 2"),
        ("EKF_Freq", "ZeroCrossing"),
        ("rocof_hz_s: -2", "post_hz: 61"),
        ("-2", ".nan"),
        ("noise_std_pu", "noise_std"),
        ("duration_s: 1.6", "duration_s: '1.6'"),
        ("master_seed: 42", "master_seed: -3"),
        ("engine: auto", "engine: native"),
        ("engine: auto", "library: external.dll"),
        ("60", "50"),
    ],
)
def test_invalid_plan_rejected_before_generation(tmp_path, monkeypatch, old, new):
    monkeypatch.setattr(
        IbrFaultV1,
        "build",
        lambda *_: pytest.fail("unexpected signal"),
    )
    path = tmp_path / "bad.yaml"
    path.write_text(RECIPE.read_text().replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError):
        load_recipe(path)
