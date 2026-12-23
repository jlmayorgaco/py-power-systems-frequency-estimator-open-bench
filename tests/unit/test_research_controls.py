"""Independent numerical and support checks for research negative controls."""

from dataclasses import replace
import hashlib

import numpy as np
import pytest

from openfreqbench.application.research_types import CASES, FS_HZ, Trial
from openfreqbench.metrics.research import score_trial
from openfreqbench.metrics.research_controls import control_rows, summarize_controls


def make_trial(scenario=CASES[0], seed=0):
    t = np.arange(20000, dtype=float) / FS_HZ
    ref = 60 - 2 * np.clip(t - 0.5, 0, 1)
    pred = np.stack([ref + 0.003, ref + 0.001, ref + 0.005])
    pred[0, 4999] = 60.125
    return Trial(
        scenario,
        seed,
        hashlib.sha256(str(seed).encode()).hexdigest(),
        t,
        np.zeros_like(t),
        ref,
        pred,
        (None, None, None),
    )


def test_controls_use_identical_primary_samples_and_frozen_past():
    trial = make_trial()
    pred = trial.predictions.copy()
    pred[0, 5000] += 1
    pred[1, 5001] = np.nan
    pred[2, 5002] = np.nan
    ref = trial.reference.copy()
    ref[5003] = np.nan
    trial = replace(trial, predictions=pred, reference=ref)
    primary = score_trial(trial)
    rows = control_rows(trial, "streaming")
    for window, start, stop in (
        ("1cy", 5000, 5167),
        ("100ms", 5000, 6000),
        ("150-500ms", 6500, 10000),
    ):
        mask = np.isfinite(pred[:, start:stop]).all(axis=0) & np.isfinite(
            ref[start:stop],
        )
        target = ref[start:stop][mask]
        candidate = np.sqrt(np.mean((pred[0, start:stop][mask] - target) ** 2)) * 1000
        for baseline, constant in (("nominal_hz", 60), ("frozen_candidate", 60.125)):
            row = next(
                r for r in rows if r["window"] == window and r["baseline"] == baseline
            )
            assert row["common"] == int(mask.sum())
            assert row["expected"] == stop - start
            assert row["candidate_mhz"] == pytest.approx(candidate)
            assert row["candidate_mhz"] == next(
                r["rmse_mhz"] for r in primary if r["window"] == window
            )
            expected = np.sqrt(np.mean((constant - target) ** 2)) * 1000
            assert row["baseline_mhz"] == pytest.approx(expected)
            assert row["delta_mhz"] == pytest.approx(candidate - expected)
    pred[:, 5000:] += 100
    changed = control_rows(replace(trial, predictions=pred), "streaming")
    assert changed[1]["baseline_mhz"] == rows[1]["baseline_mhz"]


def test_frozen_unavailable_and_reference_never_supplies_value():
    trial = make_trial(CASES[1])
    offline = control_rows(trial, "offline")
    assert offline[0]["reason"] is None
    assert offline[1]["reason"] == "offline_frozen_candidate_unavailable"
    assert offline[1]["candidate_mhz"] is offline[1]["baseline_mhz"] is None
    pred = trial.predictions.copy()
    pred[0, 4999] = np.nan
    missing = control_rows(replace(trial, predictions=pred), "streaming")
    assert missing[1]["reason"] == "missing_frozen_candidate"
    assert missing[1]["delta_mhz"] is None
    assert missing[0]["baseline_mhz"] == offline[0]["baseline_mhz"]
    ref = trial.reference.copy()
    ref[4999] = 999
    assert (
        control_rows(replace(trial, reference=ref), "streaming")[1]["baseline_mhz"]
        == control_rows(trial, "streaming")[1]["baseline_mhz"]
    )


def test_failure_and_coverage_threshold():
    trial = make_trial(CASES[1])
    failed = control_rows(replace(trial, reasons=(None, "failed", None)), "streaming")
    assert all(r["common"] == 0 and r["reason"] == "trial_failure" for r in failed)
    assert all(
        r["status"] == "withheld" for r in summarize_controls(failed, [CASES[1]], [0])
    )
    pred = trial.predictions.copy()
    pred[1, 5000:5750] = np.nan
    rows = control_rows(replace(trial, predictions=pred), "streaming")
    assert all(
        r["status"] == "diagnostic" for r in summarize_controls(rows, [CASES[1]], [0])
    )
    pred[1, 5750] = np.nan
    rows = control_rows(replace(trial, predictions=pred), "streaming")
    assert all(
        r["status"] == "withheld" for r in summarize_controls(rows, [CASES[1]], [0])
    )
    assert all(r["reason"] == "insufficient_three_way_support" for r in rows)


def test_summary_identity_and_invalid_rows():
    trial = make_trial(CASES[1])
    rows = control_rows(trial, "streaming")
    other = control_rows(
        replace(make_trial(CASES[1], 1), signal_sha256=trial.signal_sha256),
        "streaming",
    )
    summary = summarize_controls(rows + other, [CASES[1]], [0, 1])
    assert all(r["status"] == "withheld" and r["eligible"] == 0 for r in summary)
    assert all(r["reason"] == "duplicate_input" for r in summary)
    with pytest.raises(ValueError, match="Duplicate"):
        summarize_controls([*rows, rows[0]], [CASES[1]], [0])
    forged = [dict(r, expected=1) for r in rows]
    assert all(
        r["reason"] == "inconsistent_trial"
        for r in summarize_controls(forged, [CASES[1]], [0])
    )
    forged = [dict(r, delta_mhz=123456) for r in rows]
    assert all(
        r["status"] == "withheld" for r in summarize_controls(forged, [CASES[1]], [0])
    )
    assert all(
        r["status"] == "withheld" for r in summarize_controls(rows, [CASES[1]], [0, 1])
    )
    with pytest.raises(ValueError):
        control_rows(trial, "unknown")


def test_paired_bootstrap_and_no_synthetic_replicates():
    rows = []
    differences = []
    for seed in range(60):
        trial = make_trial(CASES[1], seed)
        pred = trial.predictions.copy()
        pred[0, 5000:] = trial.reference[5000:] + seed / 1000
        current = control_rows(replace(trial, predictions=pred), "streaming")
        rows.extend(current)
        differences.append(current[0]["delta_mhz"])
    summary = summarize_controls(rows, [CASES[1]], list(range(60)))
    rng = np.random.default_rng(40918)
    means = np.asarray(differences)[rng.integers(60, size=(10000, 60))].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    assert summary[0]["status"] == "ok"
    assert summary[0]["delta_mhz"] == pytest.approx(np.mean(differences))
    assert summary[0]["low_mhz"] == pytest.approx(lo)
    assert summary[0]["high_mhz"] == pytest.approx(hi)
    short = summarize_controls(rows[:-2], [CASES[1]], list(range(59)))
    assert short[0]["status"] == "diagnostic" and short[0]["low_mhz"] is None


def test_inconsistent_controls_and_primary_overflow_withhold():
    trial = make_trial(CASES[1])
    rows = control_rows(trial, "streaming")
    forged = [dict(r) for r in rows]
    forged[1]["candidate_mhz"] += 1
    forged[1]["delta_mhz"] = forged[1]["candidate_mhz"] - forged[1]["baseline_mhz"]
    assert all(
        r["status"] == "withheld" and "inconsistent_trial" in r["reason"]
        for r in summarize_controls(forged, [CASES[1]], [0])
    )
    pred = trial.predictions.copy()
    pred[2, 5000:] = 1e308
    failed = control_rows(replace(trial, predictions=pred), "streaming")
    assert all(r["reason"] == "nonfinite_rmse" for r in failed)
    assert all(
        r["status"] == "withheld" for r in summarize_controls(failed, [CASES[1]], [0])
    )
    with pytest.raises(ValueError, match="identity"):
        summarize_controls([dict(rows[0], signal_sha256="xyz")], [CASES[1]], [0])
