import numpy as np

from openfreqbench.metrics.candidate_report import (
    choose,
    paired_ci,
    timings,
    window_scores,
)


def test_window_scores_shared_support_and_failure_invalidation():
    ref = np.zeros(100)
    pred = np.vstack([np.ones(100) * 0.001, np.ones(100) * 0.002])
    pred[1, :4] = np.nan
    rows = window_scores(ref, pred, 0, 100, (None, "failed"))
    assert rows[0] == {
        "expected": 100,
        "valid": 100,
        "common": 0,
        "rmse_mhz": None,
        "reason": "insufficient_common_support",
    }
    assert rows[1]["reason"] == "failed"


def test_window_scores_95_percent_and_overflow_withholding():
    ref = np.zeros(100)
    pred = np.ones((1, 100))
    pred[0, :5] = np.nan
    row = window_scores(ref, pred, 0, 100, (None,))[0]
    assert row["common"] == 95 and row["rmse_mhz"] == 1000
    huge = np.array([[-1e308, 1e308]])
    row = window_scores(np.array([1e308, -1e308]), huge, 0, 2, (None,))[0]
    assert row["rmse_mhz"] is None and row["reason"] == "nonfinite_rmse"


def test_timings_requires_shared_95_percent_and_confirmed_run():
    ref = np.zeros(300)
    pred = np.ones((2, 300))
    pred[:, 101:] = 0
    pred[1, :20] = np.nan
    got = timings(ref, pred, 100, (None, None))
    assert got[0]["acquisition_ms"] == 0
    assert got[0]["recovery_ms"] is None  # only 199 consecutive samples
    ref = np.zeros(501)
    pred = np.zeros((2, 501))
    pred[1, 101:121] = np.nan
    assert timings(ref, pred, 100, (None, None))[0]["recovery_ms"] == 2.1
    pred[1, 121] = np.nan
    assert timings(ref, pred, 100, (None, None))[0]["recovery_ms"] is None
    ref = np.zeros(300)
    assert timings(ref, np.zeros((1, 300)), None, (None,)) == [
        {"acquisition_ms": 0.0, "recovery_ms": None},
    ]


def test_choose_and_paired_ci_negative_cases():
    assert choose([None, float("nan"), 3.0, 1.0]) == {
        "first": 0,
        "typical": 2,
        "worst": 2,
    }
    assert choose([0.1, 0.2])["typical"] == 0
    assert choose([None, float("inf")]) == {"first": 0, "typical": None, "worst": None}
    assert paired_ci([0.0] * 59 + [None]) == (None, None)
    assert paired_ci([0.0] * 60) == (0.0, 0.0)
