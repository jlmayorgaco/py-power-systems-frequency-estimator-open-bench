"""Paired-window contrast tests for direction, reversal, and missing data."""

from copy import deepcopy

import pytest

from openfreqbench.stats.paired_contrasts import paired_window_contrasts


def make_rows(seeds=(1, 2, 3)):
    rows = []
    for seed in seeds:
        for sign in (-1, 1):
            for method, cycle_rmse, short_rmse in (
                ("EKF_Freq", 0.2, 0.5),
                ("ZeroCrossing", 0.2, 0.2),
            ):
                for window, rmse in (("1cycle", cycle_rmse), ("100ms", short_rmse)):
                    rows.append(
                        {
                            "seed": seed,
                            "sign": sign,
                            "window": window,
                            "method": method,
                            "scenario": f"step_{sign:+d}",
                            "signal_sha256": f"signal-{seed}-{sign}",
                            "status": "ok",
                            "rmse_hz": rmse,
                            "coverage": 1.0,
                        },
                    )
    return rows


def test_primary_contrast_is_short_window_minus_cycle_window():
    result = paired_window_contrasts(make_rows(), [1, 2, 3], n_resamples=500)
    assert result["primary"]["mean_hz"] == pytest.approx(0.3)
    assert result["primary"]["planned"] == 3
    assert result["primary"]["observed"] == 3
    assert result["primary"]["eligible"] == 3
    assert result["by_sign"]["-1"]["mean_hz"] == pytest.approx(0.3)
    assert result["by_sign"]["+1"]["mean_hz"] == pytest.approx(0.3)


def test_reversing_methods_flips_only_the_contrast_sign():
    forward = paired_window_contrasts(make_rows(), [1, 2, 3], n_resamples=500)
    reverse = paired_window_contrasts(
        make_rows(),
        [1, 2, 3],
        method_a="ZeroCrossing",
        method_b="EKF_Freq",
        n_resamples=500,
    )
    assert forward["primary"]["mean_hz"] == pytest.approx(
        -reverse["primary"]["mean_hz"],
    )
    assert forward["primary"]["eligible"] == reverse["primary"]["eligible"] == 3


def test_incomplete_seed_pair_is_failure_and_does_not_change_mean():
    rows = make_rows()
    rows = [
        row
        for row in rows
        if not (
            row["seed"] == 1
            and row["sign"] == 1
            and row["window"] == "100ms"
            and row["method"] == "ZeroCrossing"
        )
    ]
    result = paired_window_contrasts(rows, [1, 2, 3], n_resamples=500)
    primary = result["primary"]
    assert primary["planned"] == 3
    assert primary["observed"] == 3
    assert primary["eligible"] == 2
    assert primary["mean_hz"] == pytest.approx(0.3)
    assert primary["excluded"]["missing_pair"] == 1
    assert result["by_sign"]["-1"]["eligible"] == 3
    assert result["by_sign"]["+1"]["eligible"] == 2


def test_identity_and_coverage_mismatches_exclude_seed():
    rows = deepcopy(make_rows())
    bad = next(
        row
        for row in rows
        if row["seed"] == 2
        and row["sign"] == -1
        and row["window"] == "100ms"
        and row["method"] == "EKF_Freq"
    )
    bad["signal_sha256"] = "different-signal"
    low_coverage = next(
        row
        for row in rows
        if row["seed"] == 3
        and row["sign"] == 1
        and row["window"] == "100ms"
        and row["method"] == "EKF_Freq"
    )
    low_coverage["coverage"] = 0.9
    result = paired_window_contrasts(rows, [1, 2, 3], n_resamples=500)
    assert result["primary"]["eligible"] == 1
    assert result["primary"]["excluded"] == {"coverage": 1, "identity_mismatch": 1}


def test_duplicate_rows_and_unknown_sign_are_rejected():
    rows = make_rows()
    with pytest.raises(ValueError, match="Duplicate row"):
        paired_window_contrasts([*rows, rows[0]], [1, 2, 3])
    rows[0]["sign"] = 0
    with pytest.raises(ValueError, match="Unexpected seed, step sign"):
        paired_window_contrasts(rows, [1, 2, 3])
