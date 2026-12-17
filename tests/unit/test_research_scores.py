"""Independent numerical and support checks for the research scorer."""

from __future__ import annotations

from dataclasses import replace
import hashlib

import numpy as np
import pytest

from openfreqbench.application.research_types import CASES, FS_HZ, METHODS, Trial
from openfreqbench.metrics.research import score_trial, summarize


def make_trial(scenario: str = CASES[0], seed: int = 0) -> Trial:
    t = np.arange(20000, dtype=float) / FS_HZ
    ref = np.full(t.size, 60.0)
    pred = np.stack([ref + 0.003, ref + 0.001, ref + 0.005])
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


def test_half_open_windows_units_sign_and_boundaries() -> None:
    trial = make_trial()
    pred = trial.predictions.copy()
    pred[0] = trial.reference
    pred[0, 5000] += 0.01
    pred[0, 5167] += 10
    pred[0, 6000] += 10
    pred[0, 6500] += 0.02
    pred[0, 10000] += 10
    rows = score_trial(replace(trial, predictions=pred))
    candidate = [r for r in rows if r["method"] == METHODS[0]]
    assert [r["window"] for r in candidate] == ["1cy", "100ms", "150-500ms"]
    assert [r["expected"] for r in candidate] == [167, 1000, 3500]
    assert candidate[0]["rmse_mhz"] == pytest.approx(10 / np.sqrt(167))
    assert candidate[1]["rmse_mhz"] == pytest.approx(np.sqrt((10**2 + 10000**2) / 1000))
    assert candidate[2]["rmse_mhz"] == pytest.approx(20 / np.sqrt(3500))
    result = summarize(score_trial(trial), [CASES[0]], [0])
    assert result[0]["delta_mhz"] == pytest.approx(2)
    assert result[1]["delta_mhz"] == pytest.approx(-2)
    assert all(r["status"] == "diagnostic" and r["low_mhz"] is None for r in result)


def test_shared_support_and_marginal_counts() -> None:
    trial = make_trial(CASES[1])
    pred = trial.predictions.copy()
    pred[0, 5000:5500] = np.nan
    pred[1, 5500:6000] = np.nan
    ref = trial.reference.copy()
    ref[6000:6250] = np.nan
    rows = score_trial(replace(trial, predictions=pred, reference=ref))
    assert [r["valid"] for r in rows] == [14250, 14250, 14750]
    assert [r["common"] for r in rows] == [13750] * 3
    assert all(
        r["rmse_mhz"] == pytest.approx(x) for r, x in zip(rows, [3, 1, 5], strict=True)
    )
    summary = summarize(rows, [CASES[1]], [0])
    assert all(r["status"] == "withheld" and r["eligible"] == 0 for r in summary)
    assert summary[0]["min_coverage"] == pytest.approx(13750 / 15000)
    assert "insufficient_three_way_support" in summary[0]["reason"]


def test_exact_95_percent_and_zero_support() -> None:
    trial = make_trial(CASES[1])
    pred = trial.predictions.copy()
    pred[0, 5000:5750] = np.nan
    result = summarize(score_trial(replace(trial, predictions=pred)), [CASES[1]], [0])
    assert result[0]["min_coverage"] == 0.95
    assert result[0]["status"] == "diagnostic"
    pred[0, 5750] = np.nan
    assert (
        summarize(score_trial(replace(trial, predictions=pred)), [CASES[1]], [0])[0][
            "status"
        ]
        == "withheld"
    )
    pred[0] = np.nan
    rows = score_trial(replace(trial, predictions=pred))
    assert all(r["common"] == 0 and r["rmse_mhz"] is None for r in rows)
    assert summarize(rows, [CASES[1]], [0])[0]["status"] == "withheld"


def test_failures_missing_blocks_and_duplicate_inputs() -> None:
    trial = make_trial()
    failed = score_trial(replace(trial, reasons=("failed", None, None)))
    assert failed[0]["valid"] == 0 and failed[0]["reason"] == "failed"
    assert all(r["status"] == "withheld" for r in summarize(failed, [CASES[0]], [0]))
    rows = score_trial(trial)
    results = summarize(rows[:-1], [CASES[0]], [0, 1])
    assert all(r["status"] == "withheld" for r in results)
    assert results[0]["eligible"] == 1
    assert results[0]["reason"] == "missing_trial_or_method"
    repeated = score_trial(
        replace(make_trial(seed=1), signal_sha256=trial.signal_sha256),
    )
    results = summarize(rows + repeated, [CASES[0]], [0, 1])
    assert all(r["status"] == "withheld" and r["eligible"] == 0 for r in results)
    assert results[0]["reason"] == "duplicate_input"
    with pytest.raises(ValueError, match="Duplicate score row"):
        summarize([*rows, rows[0]], [CASES[0]], [0])
    inconsistent = [dict(r) for r in rows]
    inconsistent[0]["common"] -= 1
    assert summarize(inconsistent, [CASES[0]], [0])[0]["status"] == "withheld"
    assert summarize(inconsistent, [CASES[0]], [0])[0]["reason"] == "inconsistent_trial"
    forged = [dict(r, expected=1, valid=1, common=1) for r in rows]
    assert summarize(forged, [CASES[0]], [0])[0]["reason"] == "inconsistent_trial"


def test_paired_bootstrap_matches_independent_draws() -> None:
    rows = []
    differences = []
    for seed in range(60):
        trial = make_trial(CASES[1], seed)
        pred = trial.predictions.copy()
        pred[0] = trial.reference + seed / 1000
        rows.extend(score_trial(replace(trial, predictions=pred)))
        differences.append(seed - 1)
    result = summarize(rows, [CASES[1]], list(range(60)))[0]
    rng = np.random.default_rng(40918)
    samples = np.asarray(differences)[rng.integers(60, size=(10000, 60))].mean(axis=1)
    lo, hi = np.percentile(samples, [2.5, 97.5])
    assert result["status"] == "ok"
    assert result["delta_mhz"] == pytest.approx(np.mean(differences))
    assert result["low_mhz"] == pytest.approx(lo)
    assert result["high_mhz"] == pytest.approx(hi)
    short = summarize([r for r in rows if r["seed"] < 59], [CASES[1]], list(range(59)))[
        0
    ]
    assert short["status"] == "diagnostic" and short["high_mhz"] is None


def test_malformed_trial_rejected() -> None:
    trial = make_trial()
    with pytest.raises(ValueError, match="Predictions"):
        score_trial(replace(trial, predictions=trial.predictions[:2]))
    with pytest.raises(ValueError, match="regular"):
        score_trial(replace(trial, time=trial.time + 0.01))
    with pytest.raises(ValueError, match="Unknown"):
        score_trial(replace(trial, scenario="unknown"))


def test_partial_time_grid_masked_and_complex_inputs():
    trial = make_trial()
    with pytest.raises(ValueError):
        score_trial(
            replace(
                trial,
                time=trial.time[:-1],
                reference=trial.reference[:-1],
                voltage=trial.voltage[:-1],
                predictions=trial.predictions[:, :-1],
            ),
        )
    for invalid in (
        np.ma.array(trial.predictions, mask=True),
        trial.predictions.astype(complex),
    ):
        with pytest.raises(ValueError):
            score_trial(replace(trial, predictions=invalid))
    with pytest.raises(ValueError):
        score_trial(replace(trial, signal_sha256="bad"))
