"""ATLAS plots preserve absent cells and reject incomparable performance costs."""

import numpy as np
import pytest

from openfreqbench.application.atlas import AtlasCase, AtlasDesign, AtlasResult
from openfreqbench.application.paired import EventCase, PairedTrial, Prediction
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.metrics.event_windows import WindowScore
from openfreqbench.plotting.atlas_severity import (
    CostMeasurement,
    ParetoCandidate,
    build_pareto_frontier,
    build_severity_map,
    cost_from_profile,
    draw_pareto_frontier,
    draw_severity_map,
)
from openfreqbench.profiling.phases import PhaseSummary, ProfileReport
from openfreqbench.tuning.protocol import TuningProtocol


def _atlas_result():
    tuning = TuningProtocol.freeze(
        tuning_seeds=(1,),
        validation_seeds=(2,),
        test_seeds=(3, 4),
        search_space={"gain": (1,)},
        objective="RMSE_HZ",
        budget=1,
        fs_hz=1000,
    )
    design = AtlasDesign.create(
        parameter="rocof",
        unit="Hz/s",
        magnitudes=(1.0, 2.0),
        tuning_protocol=tuning,
    )
    time_s = np.arange(10) / 1000
    case = EventCase(
        "fixture",
        3,
        1000,
        60,
        0.0,
        time_s,
        np.ones(10),
        np.full(10, 60.0),
    )
    prediction = Prediction(
        "method-a",
        np.full(10, 60.01),
        np.ones(10, dtype=bool),
        (WindowScore("window-a", "ok", 10, 10, 10, 0.01, 0.01),),
    )
    trial = PairedTrial(case, case.signal_sha256(), (prediction,))
    return AtlasResult(
        design,
        EvaluationProtocol.event(60),
        ("method-a",),
        (AtlasCase(1.0, -1, trial),),
    )


def _candidate(method, accuracy, cost, *, device="cpu-A", conditions="a" * 64):
    return ParetoCandidate(
        method,
        accuracy,
        "m1_rmse_hz",
        "Hz",
        CostMeasurement(method, cost, device, conditions, 3),
    )


def test_severity_map_keeps_values_and_marks_absent_combinations():
    severity_map = build_severity_map(_atlas_result(), "method-a", "window-a")
    assert severity_map.severity_values == (-2.0, -1.0, 1.0, 2.0)
    by_severity = {cell.signed_severity: cell for cell in severity_map.cells}
    assert by_severity[-1.0].value_hz == pytest.approx(0.01)
    assert by_severity[-1.0].observed == 1
    assert by_severity[-1.0].planned == 2
    assert by_severity[-1.0].missing is False
    assert by_severity[2.0].value_hz is None
    assert by_severity[2.0].missing is True

    figure, ax = draw_severity_map(severity_map)
    assert "Hz/s" in ax.get_xlabel()
    assert "missing" in ax.get_title()
    figure.clear()


def test_pareto_frontier_excludes_dominated_candidate():
    result = build_pareto_frontier(
        (
            _candidate("fast-and-accurate", 0.1, 1.0),
            _candidate("dominated", 0.2, 2.0),
            _candidate("slow-accuracy-winner", 0.05, 3.0),
        ),
    )
    assert {point.method_id for point in result.frontier} == {
        "fast-and-accurate",
        "slow-accuracy-winner",
    }
    assert result.dominated == ("dominated",)
    figure, ax = draw_pareto_frontier(result)
    assert ax.get_xlabel() == "m1_rmse_hz (Hz)"
    assert "cpu-A" in ax.get_title()
    figure.clear()


def test_different_devices_block_joint_frontier_with_reason():
    with pytest.raises(ValueError, match="different devices"):
        build_pareto_frontier(
            (
                _candidate("cpu", 0.1, 1.0, device="cpu-A"),
                _candidate("gpu", 0.2, 0.8, device="gpu-B"),
            ),
        )


def test_incompatible_conditions_are_filtered_when_reference_is_explicit():
    result = build_pareto_frontier(
        (
            _candidate("comparable", 0.1, 1.0),
            _candidate("other-condition", 0.05, 0.5, conditions="b" * 64),
        ),
        device_id="cpu-A",
        conditions_sha256="a" * 64,
    )
    assert [point.method_id for point in result.frontier] == ["comparable"]
    assert result.excluded == (
        ("other-condition", "incompatible_measurement_conditions"),
    )


def test_cost_requires_a_successful_processing_profile_median():
    report = ProfileReport(
        "profile-run",
        "c" * 64,
        "d" * 64,
        3,
        {"platform": "test"},
        (),
        (),
        (
            PhaseSummary("initialization", 3, 3, 0, 0, 0.1, 0.1, None),
            PhaseSummary("processing", 3, 3, 0, 0, 0.2, 0.15, 100),
            PhaseSummary("close", 3, 3, 0, 0, 0.1, 0.1, None),
        ),
    )
    cost = cost_from_profile(
        "method-a",
        report,
        device_id="cpu-A",
        conditions_sha256="e" * 64,
    )
    assert cost.cpu_seconds == pytest.approx(0.15)
    assert cost.phase == "processing" and cost.source == "phase-profile"
