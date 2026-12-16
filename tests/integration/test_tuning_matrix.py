"""Objective-specific tuning artifacts retain independent selections and provenance."""

import numpy as np
import pytest

from openfreqbench.application.tuning_matrix import (
    M1_RMSE_HZ,
    M5_TRIP_RISK_S,
    require_confirmatory_selection,
    resolve_selection,
    run_objective_search,
    select_trace,
)


def _search(objective, score):
    return run_objective_search(
        objective,
        [{"gain": 0}, {"gain": 1}],
        lambda params, seed, selected: score(params["gain"]),
        tuning_seeds=(10, 11),
        evaluation_seeds=(30, 31, 32),
        capture_signals=False,
    )


def test_m1_and_m5_keep_independent_optima_search_and_weight_identities():
    m1 = _search(M1_RMSE_HZ, lambda gain: (gain - 1) ** 2)
    m5 = _search(M5_TRIP_RISK_S, lambda gain: gain**2)
    assert dict(m1.selected_parameters) == {"gain": 1}
    assert dict(m5.selected_parameters) == {"gain": 0}
    assert m1.objective.unit == "Hz" and m5.objective.unit == "s"
    assert m1.objective.budget == m5.objective.budget == 20
    assert m1.search_sha256 != m5.search_sha256
    assert m1.weights_sha256 != m5.weights_sha256
    assert m1.tuning_seeds == (10, 11)
    assert m1.evaluation_seeds == (30, 31, 32)
    assert not m1.capture_signals
    selected = resolve_selection("artifact_tuned", defaults={"gain": 99}, artifact=m1)
    assert selected.weights_sha256 == m1.weights_sha256
    assert selected.artifact_sha256 is not None
    require_confirmatory_selection(selected)
    default_selection = resolve_selection("default", defaults={"gain": 5})
    fixed_selection = resolve_selection(
        "fixed",
        defaults={"gain": 5},
        fixed={"gain": 2},
    )
    assert default_selection.policy == "default" and dict(
        default_selection.parameters,
    ) == {"gain": 5}
    assert fixed_selection.policy == "fixed" and dict(fixed_selection.parameters) == {
        "gain": 2,
    }


def test_tuning_seed_cannot_overlap_evaluation_seed():
    with pytest.raises(ValueError, match="disjoint"):
        run_objective_search(
            M1_RMSE_HZ,
            [{"gain": 1}],
            lambda *_: 0.1,
            tuning_seeds=(10, 30),
            evaluation_seeds=(30, 31),
            capture_signals=False,
        )


def test_missing_artifact_is_not_replaced_by_defaults_and_oracle_is_blocked():
    with pytest.raises(FileNotFoundError, match="requires its objective artifact"):
        resolve_selection("artifact_tuned", defaults={"gain": 0})
    oracle = resolve_selection("oracle", defaults={"gain": 0}, oracle={"gain": 7})
    assert not oracle.confirmatory_eligible
    with pytest.raises(ValueError, match="cannot enter confirmation"):
        require_confirmatory_selection(oracle)


def test_trace_reconstruction_requires_new_identity_and_does_not_claim_capture():
    with pytest.raises(ValueError, match="new reconstruction identity"):
        select_trace(
            captured_trace=None,
            capture_signals=False,
            reconstruct=lambda: np.arange(4),
        )
    rebuilt = select_trace(
        captured_trace=None,
        capture_signals=False,
        reconstruct=lambda: {"time": np.arange(4), "voltage": np.ones(4)},
        reconstruction_id="replay-rebuilt-001",
    )
    assert rebuilt.origin == "reconstructed"
    assert rebuilt.reconstruction_id == "replay-rebuilt-001"
    assert not rebuilt.capture_signals
    assert len(rebuilt.trace_sha256) == 64


def test_capture_signals_and_captured_trace_provenance_are_recorded():
    trace = {"time": np.arange(4), "voltage": np.ones(4)}
    captured = select_trace(captured_trace=trace, capture_signals=True)
    assert captured.origin == "captured"
    assert captured.capture_signals
    assert captured.reconstruction_id is None
