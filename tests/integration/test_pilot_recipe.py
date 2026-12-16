"""Contract checks for the declarative 6x8 comparison pilot."""

from copy import deepcopy
from pathlib import Path

import pytest

from openfreqbench.cli.commands.pilot import (
    DEFAULT_PILOT,
    _execute,
    _signal_sha256,
    load_pilot,
    pilot_plan,
    validate_pilot,
)
from openfreqbench.core.registry import ScenarioRegistry

RECIPE = Path(__file__).parents[2] / "examples" / "pilot_6x8.yaml"


def test_recipe_expands_to_48_predeclared_candidates_with_windows_and_reasons():
    data = load_pilot(RECIPE)
    cases = pilot_plan(data)
    assert len(cases) == 48
    assert sum(case["status"] == "eligible" for case in cases) == 13
    for case in cases:
        assert case["reference"]
        assert case["score_window_s"][0] < case["score_window_s"][1]
        assert case["coverage_window_s"][0] < case["coverage_window_s"][1]
        assert case["validation"]
        if case["status"] == "excluded":
            assert case["reason"]
    sine = next(case for case in cases if case["family"] == "steady_sine")
    assert sine["score_window_s"] == [0.5, 2.0]


def test_every_candidate_uses_same_signal_reference_for_a_scenario_seed():
    data = load_pilot(RECIPE)
    seen = {}
    for scenario_spec in data["scenarios"]:
        for seed in data["protocol"]["seeds"]:
            identities = set()
            for _method in data["matrix"][scenario_spec["family"]]:
                scenario = ScenarioRegistry.build(
                    scenario_spec["id"],
                    scenario_spec["params"],
                )
                waveform = scenario.configure(seed=seed).build()
                identities.add(_signal_sha256(waveform))
            if identities:
                assert len(identities) == 1
                seen[(scenario_spec["family"], seed)] = next(iter(identities))
    expected = sum(bool(data["matrix"][item["family"]]) for item in data["scenarios"])
    assert len(seen) == expected * len(data["protocol"]["seeds"])


def test_one_seed_executes_every_eligible_method_and_preserves_metrics():
    data = deepcopy(load_pilot(RECIPE))
    data["protocol"]["seeds"] = [42]
    result = _execute(data)
    assert len(result["results"]) == 13
    successful_methods = {
        row["case"]["method"]
        for row in result["results"]
        if row.get("rmse_hz") is not None
    }
    assert successful_methods == set(data["methods"])
    assert all(row["signal_sha256"] for row in result["results"])
    assert all(
        row["effective_config"]["decim"] == 10
        for row in result["results"]
        if row["case"]["method"] == "RLS"
    )
    assert all(row["included"] == row["meets_coverage"] for row in result["results"])


def test_frozen_parameters_and_packaged_recipe():
    assert DEFAULT_PILOT.read_text() == RECIPE.read_text()
    data = deepcopy(load_pilot(RECIPE))
    data["methods"]["RLS"]["config"]["decim"] = 50
    with pytest.raises(ValueError, match="RLS configuration"):
        validate_pilot(data)
    data = deepcopy(load_pilot(RECIPE))
    data["protocol"]["seeds"] = [7, 7]
    with pytest.raises(ValueError, match="distinct seed"):
        validate_pilot(data)


def test_unvalidated_capability_is_rejected_as_a_negative_control():
    data = deepcopy(load_pilot(RECIPE))
    data["matrix"]["harmonics"].append("SOGI_PLL")
    data["methods"]["SOGI_PLL"]["validated_families"].append("harmonics")
    with pytest.raises(ValueError, match="Unvalidated capability"):
        validate_pilot(data)
