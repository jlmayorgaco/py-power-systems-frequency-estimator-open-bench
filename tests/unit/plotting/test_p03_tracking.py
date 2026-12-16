"""Tests for the saved-trace P03 temporal panel reconstruction."""

import csv
import json

import numpy as np
import pytest

from openfreqbench.plotting.p03_tracking import (
    P03_TRACKING_SPECS,
    TrackingTrace,
    aggregate_tracking_panel,
    plot_p03_tracking,
)


def _trace(
    estimator: str = "EKF",
    *,
    event: float = 0.4,
    shift: float = 0.0,
    seed: int = 1,
    valid: np.ndarray | None = None,
    reference: np.ndarray | None = None,
) -> TrackingTrace:
    time = np.linspace(-0.2, 1.2, 141) + event + shift
    aligned = time - event - shift
    estimate = 60.0 + aligned
    mask = np.ones(time.size, dtype=bool) if valid is None else valid
    ref = np.full(time.size, 60.0) if reference is None else reference
    return TrackingTrace(
        "IEEE_Phase_Jump_60",
        estimator,
        seed,
        time,
        estimate,
        mask,
        ref,
        event + shift,
        f"sha-{seed}",
    )


def test_specs_fix_five_900_point_grids_and_absolute_panel() -> None:
    assert [item.panel_id for item in P03_TRACKING_SPECS] == [
        "00",
        "01",
        "10",
        "11",
        "21",
    ]
    assert all(len(item.methods) >= 4 for item in P03_TRACKING_SPECS)
    panel = aggregate_tracking_panel([], "21")
    assert panel.time_s.size == 900
    assert panel.spec.time_origin == "absolute"
    assert panel.time_s[0] == pytest.approx(0.10)
    assert panel.time_s[-1] == pytest.approx(0.20)


def test_revised_mode_preserves_invalid_hole_and_edges_but_history_bridges() -> None:
    valid = np.ones(141, dtype=bool)
    valid[25:36] = False
    complete = _trace(valid=valid)
    trace = TrackingTrace(
        complete.scenario_id,
        complete.estimator_id,
        complete.seed,
        complete.time_s[20:-20],
        complete.estimate_hz[20:-20],
        complete.valid[20:-20],
        complete.reference_hz[20:-20],
        complete.event_time_s,
        complete.input_sha256,
    )
    revised = aggregate_tracking_panel([trace], "00", mode="revised")
    historical = aggregate_tracking_panel([trace], "00", mode="historical")
    curve = revised.estimator_median_hz["EKF"]
    hole_mask = (revised.time_s > 0.04) & (revised.time_s < 0.16)
    assert hole_mask.any() and np.isnan(curve[hole_mask]).all()
    assert np.isfinite(historical.estimator_median_hz["EKF"][hole_mask]).all()
    assert revised.estimator_n["EKF"][0] == 0


def test_event_shift_keeps_relative_curve_and_references_must_match() -> None:
    first = _trace(event=0.3)
    shifted = _trace(event=0.3, shift=0.7)
    panel_a = aggregate_tracking_panel([first], "00")
    panel_b = aggregate_tracking_panel([shifted], "00")
    np.testing.assert_allclose(
        panel_a.estimator_median_hz["EKF"],
        panel_b.estimator_median_hz["EKF"],
        equal_nan=True,
    )
    other_reference = np.full(141, 60.01)
    with pytest.raises(ValueError, match="Reference curves differ"):
        aggregate_tracking_panel(
            [first, _trace("UKF", event=0.3, reference=other_reference)],
            "00",
        )


def test_saved_table_contains_all_points_and_can_be_read_without_engine(
    tmp_path,
) -> None:
    destination = plot_p03_tracking([_trace()], tmp_path / "tracking.svg")
    assert destination.svg_path.is_file()
    rows = list(csv.DictReader(destination.data_csv.open(encoding="utf-8", newline="")))
    assert len(rows) == sum(len(spec.methods) * 900 for spec in P03_TRACKING_SPECS)
    row = next(
        row for row in rows if row["panel_id"] == "00" and row["estimator_id"] == "EKF"
    )
    assert row["panel_fingerprint"]
    assert row["input_fingerprints"] == "sha-1"
    metadata = json.loads(destination.metadata_json.read_text(encoding="utf-8"))
    assert metadata["n_points"] == 900
    assert metadata["panels"][0]["status"] == "ok"
