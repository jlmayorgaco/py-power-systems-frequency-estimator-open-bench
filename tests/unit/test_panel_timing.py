"""Synthetic checks for report-time sensitivity."""

import numpy as np
import pytest

from openfreqbench.metrics.panel_timing import timing_rows


def test_report_intervals_and_pair_differences() -> None:
    methods = [f"m{i}" for i in range(16)]
    errors = np.zeros((60, 16, 200))
    errors[:, 0, :100] = 0.03
    errors[:, 0, 100:] = 0.01
    errors[:, 1, :] = 0.02
    rows = timing_rows("synthetic", methods, errors)
    assert len(rows) == 240
    first = rows[0]
    assert (first["fps"], first["a"], first["b"], first["status"]) == (
        50,
        "m0",
        "m1",
        "ok",
    )
    assert first["min_mhz"] == pytest.approx(-10)
    assert first["max_mhz"] == pytest.approx(10)
    assert first["min_offset_ms"] == 10.1
    assert first["max_offset_ms"] == 0.1
    assert (first["a_lower"], first["b_lower"], first["reversal"]) == (100, 100, 1)
    second = rows[120]
    assert (second["fps"], second["a"], second["b"]) == (100, "m0", "m1")
    assert second["min_mhz"] == pytest.approx((np.sqrt(0.0005) - 0.02) * 1000)
    assert second["max_mhz"] == pytest.approx(second["min_mhz"])
    assert (second["min_offset_ms"], second["max_offset_ms"]) == (0.1, 0.1)
    assert (second["a_lower"], second["b_lower"], second["reversal"]) == (0, 100, 0)


def test_trial_rmse_is_averaged_before_pairing() -> None:
    errors = np.zeros((60, 16, 200))
    errors[:30, 0, :] = 0.04
    errors[:, 1, :] = 0.02
    row = timing_rows("synthetic", [str(i) for i in range(16)], errors)[0]
    assert row["min_mhz"] == pytest.approx(0, abs=1e-12)


def test_margin_and_first_ties() -> None:
    errors = np.zeros((60, 16, 200))
    errors[:, 0, :50] = 0.04
    errors[:, 1, 50:100] = 0.04
    rows = timing_rows("synthetic", [str(i) for i in range(16)], errors)
    assert rows[120]["margin10"] == 1
    assert rows[120]["reversal"] == 1
    tied = next(row for row in rows if row["a"] == "2" and row["b"] == "3")
    assert tied["min_offset_ms"] == tied["max_offset_ms"] == 0.1


def test_incomplete_panel_withholds_all_pairs() -> None:
    errors = np.zeros((60, 16, 200))
    errors[59, 15, 199] = np.nan
    rows = timing_rows("synthetic", [str(i) for i in range(16)], errors)
    assert len(rows) == 240
    assert all(row["status"] == "withheld" for row in rows)
    assert all(
        np.isnan(row[key])
        for row in rows
        for key in (
            "min_mhz",
            "max_mhz",
            "min_offset_ms",
            "max_offset_ms",
            "a_lower",
            "b_lower",
            "reversal",
            "margin10",
        )
    )


def test_rejects_wrong_panel_dimensions_or_duplicate_methods() -> None:
    methods = [str(i) for i in range(16)]
    with pytest.raises(ValueError, match="shape"):
        timing_rows("synthetic", methods, np.zeros((60, 16, 199)))
    with pytest.raises(ValueError, match="distinct"):
        timing_rows("synthetic", ["same"] * 16, np.zeros((60, 16, 200)))


def test_numerical_ties_and_exact_margin() -> None:
    x = np.zeros((60, 16, 200))
    names = [str(i) for i in range(16)]
    x[:, 0, :100] = 0.01
    x[:, 1, 100:] = 0.01
    assert timing_rows("F34", names, x)[0]["margin10"] == 0
    x.fill(0)
    x[:30, 0, :100] = 0.04
    x[:, 1, :100] = 0.02
    x[:30, 1, 100:] = 0.04
    x[:, 0, 100:] = 0.02
    assert timing_rows("F34", names, x)[0]["reversal"] == 0
    for bad in (np.ma.array(x, mask=True), x.astype(complex), x.astype(bool)):
        with pytest.raises(ValueError):
            timing_rows("F34", names, bad)
