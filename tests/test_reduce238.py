import numpy as np
import pytest
from scripts.reduce238 import paired_window, planned_blocks, stats


def test_common_support_and_threshold():
    ref = np.zeros(100)
    anchor = np.ones(100)
    y = np.full(100, 2.0)
    y[:5] = np.nan
    fraction, delta = paired_window(y, ref, anchor, 0, 100)
    assert fraction == 0.95
    assert delta == 1.0
    y[5] = np.nan
    assert paired_window(y, ref, anchor, 0, 100)[1] is None


def test_paired_stats_and_withholding():
    result = stats([-1.0, 1.0])
    assert result["mean"] == 0
    assert result["mcse"] == pytest.approx(1)
    assert result["reversal"] == 1
    assert stats([1.0])["mcse"] is None
    assert stats([])["mean"] is None


def test_missing_anchor_and_short_window():
    y = np.ones(99)
    assert paired_window(y, y, y, 0, 100)[0] == 0.99
    assert paired_window(y, y, y, 0, 110)[1] is None
    assert paired_window(y, y, np.full(99, np.nan), 0, 99)[1] is None


def test_planned_denominators_exclude_incompatible_methods():
    profile = {
        "methods": {
            "three": {"spec": {"is_three_phase": True}},
            "single": {"spec": {"is_three_phase": False}},
        },
    }
    case = {"reference_kind": "analytic", "nominal": 50, "stochastic": True}
    assert planned_blocks("case", "single", case, profile) == 60
    assert planned_blocks("case", "three", case, profile) == 0
    assert planned_blocks("case", "TKEOBackwardV1", case, profile) == 0
    assert planned_blocks("case", "PI_GRU", case, profile) == 0
    assert planned_blocks("case", "Baseline_Passthrough", case, profile) == 60
    assert (
        planned_blocks(
            "case",
            "ZeroCrossing.measured-v1",
            {**case, "stochastic": False},
            profile,
        )
        == 1
    )
    assert (
        planned_blocks(
            "case",
            "single",
            {**case, "reference_kind": "unavailable"},
            profile,
        )
        == 0
    )
