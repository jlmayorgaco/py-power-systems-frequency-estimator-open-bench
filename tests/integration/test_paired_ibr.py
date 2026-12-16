"""A real scenario, the registry, two scalar methods and event-window metrics."""

import numpy as np
import pytest

from openfreqbench.core.errors import TuningFirewallError
from openfreqbench.core.registry import ScenarioRegistry
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.runners.paired import run_registered_pairs


@pytest.mark.parametrize(
    "params",
    [{}, {"mode": "step", "post_hz": 59, "rocof_hz_s": None}],
)
def test_replay_survives_reordering_and_matches_raw_window(params):
    scenario = ScenarioRegistry.build("IBR_Fault_v1", {"duration_s": 1.05, **params})
    names = ["ZeroCrossing", "EKF_Freq"]
    pairs = list(run_registered_pairs(scenario, names, master_seed=23, n_runs=2))
    replay = run_registered_pairs(scenario, names[::-1], master_seed=23, n_runs=2)
    assert [p.case.seed for p in pairs] == SeedSchedule(23, 2).seeds()
    assert len({p.signal_sha256 for p in pairs}) == 2
    for trial, repeat in zip(pairs, replay, strict=True):
        assert trial.signal_sha256 == repeat.signal_sha256
        for a, b in zip(trial.predictions, reversed(repeat.predictions), strict=True):
            assert a.method_id == b.method_id
            np.testing.assert_array_equal(a.frequency_hz, b.frequency_hz)
            assert a.scores == b.scores
            assert [s.expected for s in a.scores] == [167, 1000, 3500]
            score = a.scores[1]
            assert score.status == "ok"
            error = a.frequency_hz[5000:6000] - trial.case.reference_hz[5000:6000]
            assert score.rmse_hz == pytest.approx(np.sqrt(np.mean(error**2)))
            assert score.peak_hz == pytest.approx(np.max(abs(error)))
    assert scenario.seed == 42


def test_incomplete_event_and_tuning_firewall():
    scenario = ScenarioRegistry.build("IBR_Fault_v1", {"duration_s": 0.55})
    with pytest.raises(TuningFirewallError):
        ScenarioRegistry.check_tuning_allowed(scenario.scenario_id)
    trial = next(
        run_registered_pairs(
            scenario,
            ["ZeroCrossing", "EKF_Freq"],
            master_seed=6,
            n_runs=1,
        ),
    )
    for prediction in trial.predictions:
        assert [s.observed for s in prediction.scores] == [167, 500, 0]
        assert all(
            s.rmse_hz is None and s.status == "incomplete"
            for s in prediction.scores[1:]
        )


@pytest.mark.parametrize(
    ("name", "params", "reason"),
    [
        ("IBR_Fault_v1", {"nominal_hz": 50}, "support"),
        ("G1_E1_1_Pure_60Hz", {"T_s": 0.1}, "event_s"),
    ],
)
def test_incompatible_input_is_explicit(name, params, reason):
    with pytest.raises(ValueError, match=reason):
        list(
            run_registered_pairs(
                ScenarioRegistry.build(name, params),
                ["ZeroCrossing", "EKF_Freq"],
                master_seed=1,
                n_runs=1,
            ),
        )


def test_reject_unimplemented_estimator(monkeypatch):
    monkeypatch.setattr(
        EstimatorRegistry,
        "_scaffold_classes",
        frozenset({EstimatorRegistry.get("GRU_Regressor")}),
    )
    with pytest.raises(ValueError, match="no implementation"):
        run_registered_pairs(
            ScenarioRegistry.build("IBR_Fault_v1"),
            ["ZeroCrossing", "GRU_Regressor"],
            master_seed=42,
            n_runs=1,
        )
