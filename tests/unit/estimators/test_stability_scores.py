"""A finite estimate can still be wrong. Missing samples never create longer slopes."""

import math

import pytest
from scripts.evaluate_stability import assess


def test_clipping_is_counted_even_for_complete_records():
    score = assess([80.0, 80.0, 80.0], 0.0)
    assert score["passes_finiteness"]
    assert score["at_or_outside_40_80_hz"] == 3
    assert score["fe_rmse_hz"] == 20 and score["interval_rfe_rmse_hz_s"] == 0


def test_missingness_budget_and_no_bridged_slope():
    values = [60.0, 60.0, math.nan, 70.0]
    assert not assess(values, 0.0)["passes_finiteness"]
    row = assess(values, 0.25)
    assert row["passes_finiteness"] and row["valid_intervals"] == 1
    assert row["interval_rfe_rmse_hz_s"] == 0
    assert assess([60.0, math.inf, 60.0], 1.0)["interval_rfe_rmse_hz_s"] is None
    with pytest.raises(ValueError):
        assess(values, -0.1)
