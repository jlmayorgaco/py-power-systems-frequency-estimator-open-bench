"""Integration tests for the eight-panel saved-data P03 dashboard."""

import csv
import json

import numpy as np
import pytest

from openfreqbench.plotting.p03_dashboard import (
    DashboardObservation,
    build_p03_dashboard,
    pareto_mask,
)
from openfreqbench.plotting.p03_tracking import P03_TRACKING_SPECS, TrackingTrace


def _observation(
    method: str,
    seed: int,
    *,
    rmse: float = 0.1,
    mae: float | None = 0.01,
    trip: float | None = 1.0,
    cpu: float | None = 2.0,
    hardware: str = "cpu-a",
    policy: str = "fixed",
    profile: str = "paper-profile",
    scenario: str = "Case",
) -> DashboardObservation:
    return DashboardObservation(
        profile,
        scenario,
        "Model-based",
        method,
        seed,
        rmse,
        mae,
        trip,
        cpu,
        hardware,
        policy,
        f"sha-{scenario}-{method}-{seed}",
    )


def _temporal_traces() -> list[TrackingTrace]:
    traces = []
    for spec in P03_TRACKING_SPECS:
        time = np.linspace(
            spec.time_window_s[0] - 0.1,
            spec.time_window_s[1] + 0.1,
            100,
        )
        for method in spec.methods[:1]:
            traces.append(
                TrackingTrace(
                    spec.scenario_id,
                    method,
                    1,
                    time,
                    np.full(time.shape, 60.0),
                    np.ones(time.shape, dtype=bool),
                    np.full(time.shape, 60.0),
                    0.5 if spec.default_event_s == 0.5 else spec.default_event_s,
                    f"trace-{spec.panel_id}",
                ),
            )
    return traces


def test_pareto_front_matches_hand_computation() -> None:
    assert pareto_mask(
        np.array([1.0, 2.0, 3.0]),
        np.array([1.0, 2.0, 0.5]),
    ).tolist() == [True, False, True]


def test_dashboard_has_eight_addressable_panels_and_preserves_zero_trip_risk(
    tmp_path,
) -> None:
    rows = [
        _observation("A", 1, mae=0.001, trip=0.0, cpu=1.0),
        _observation("B", 1, mae=0.002, trip=2.0, cpu=2.0),
        _observation("LKF2", 1),
    ]
    result = build_p03_dashboard(rows, _temporal_traces(), tmp_path / "fig2.svg")
    assert list(result.panel_rows) == ["00", "01", "10", "11", "20", "21", "30", "31"]
    zero = next(row for row in result.panel_rows["31"] if row["method"] == "A")
    assert zero["metric_mean"] == 0.0
    assert zero["metric_display"] == pytest.approx(5e-4)
    assert {row["method"] for row in result.panel_rows["30"]} == {"A", "B", "LKF2"}
    assert any(
        row["method"] == "LKF2" and row["panel_id"] == "20" for row in result.exclusions
    )
    assert result.svg_path.is_file() and result.panel_csv.is_file()
    csv_rows = list(csv.DictReader(result.panel_csv.open(encoding="utf-8", newline="")))
    assert any(
        row["panel_id"] == "31" and row["metric_mean"] == "0.0" for row in csv_rows
    )
    meta = json.loads(result.metadata_json.read_text(encoding="utf-8"))
    assert meta["panel_positions"] == ["00", "01", "10", "11", "20", "21", "30", "31"]


def test_missing_timing_keeps_scientific_panels(tmp_path) -> None:
    rows = [
        _observation("A", 1, cpu=None, mae=0.01, trip=0.0),
        _observation("B", 1, cpu=None, mae=0.02, trip=0.1),
    ]
    result = build_p03_dashboard(rows, _temporal_traces(), tmp_path / "missing.svg")
    assert len(result.panel_rows["20"]) == 2
    assert result.panel_rows["30"] == ()
    assert result.panel_rows["31"] == ()
    assert result.panel_rows["00"]


def test_cost_frontiers_are_separate_by_hardware_and_policy(tmp_path) -> None:
    rows = [
        _observation("A", 1, hardware="cpu-a", policy="fixed"),
        _observation("B", 1, hardware="gpu-b", policy="fixed"),
        _observation("C", 1, hardware="cpu-a", policy="oracle"),
    ]
    result = build_p03_dashboard(rows, _temporal_traces(), tmp_path / "groups.svg")
    panel30 = result.panel_rows["30"]
    assert {(row["hardware_id"], row["policy"]) for row in panel30} == {
        ("cpu-a", "fixed"),
        ("gpu-b", "fixed"),
        ("cpu-a", "oracle"),
    }
