"""Independent numerical tests for pair-specific research diagnostics."""

from dataclasses import replace
import hashlib
import math

import numpy as np
import pytest

from openfreqbench.application.research_types import CASES, FS_HZ, Trial
from openfreqbench.metrics.research import pair_rows, score_trial, summarize_pairs


def trial(seed=0, scenario=CASES[1]):
    t = np.arange(20000, dtype=float) / FS_HZ
    ref = np.full(t.shape, 60.0)
    return Trial(
        scenario,
        seed,
        hashlib.sha256(str(seed).encode()).hexdigest(),
        t,
        np.zeros_like(t),
        ref,
        np.stack([ref + 0.003, ref + 0.001, ref + 0.005]),
        (None, None, None),
    )


def result(rows, baseline, seeds=(0,)):
    return next(
        r
        for r in summarize_pairs(rows, [CASES[1]], list(seeds))
        if r["baseline"] == baseline
    )


def test_third_method_loss_does_not_remove_other_pair():
    x = trial()
    x.predictions[2, 5000:8000] = np.nan
    rows = pair_rows(x)
    zero = result(rows, "ZeroCrossing")
    ekf = result(rows, "EKF_Freq")
    assert zero["min_coverage"] == 1 and zero["status"] == "diagnostic"
    assert zero["delta_mhz"] == pytest.approx(2)
    assert ekf["min_coverage"] == 0.8 and ekf["status"] == "withheld"
    assert all(r["common"] == 12000 for r in score_trial(x))
    failed = pair_rows(replace(x, reasons=(None, None, "execution error")))
    assert result(failed, "ZeroCrossing")["status"] == "diagnostic"
    assert result(failed, "EKF_Freq")["status"] == "withheld"
    failed = pair_rows(replace(x, reasons=(None, "execution error", None)))
    assert result(failed, "ZeroCrossing")["status"] == "withheld"


def test_boundary_and_selection_can_reverse_sign():
    x = trial()
    x.predictions[0, 5000:5750] = 61
    full = result(pair_rows(x), "EKF_Freq")
    assert full["delta_mhz"] > 0
    x.predictions[2, 5000:5750] = np.nan
    rows = pair_rows(x)
    zero, ekf = result(rows, "ZeroCrossing"), result(rows, "EKF_Freq")
    assert zero["delta_mhz"] > 0
    assert ekf["min_coverage"] == 0.95 and ekf["status"] == "diagnostic"
    assert ekf["delta_mhz"] == pytest.approx(-2)
    x.predictions[2, 5750] = np.nan
    assert result(pair_rows(x), "EKF_Freq")["status"] == "withheld"


def test_paired_bootstrap_uses_whole_blocks():
    rows = []
    differences = []
    for seed in range(60):
        x = trial(seed)
        # Both errors share a varying offset. Their difference is fixed per block.
        x.predictions[0] = 60 + (seed + 2) / 1024
        x.predictions[1] = 60 + (seed + 1) / 1024
        if seed % 2:
            x.predictions[0] = 60 + (seed + 4) / 1024
        rows.extend(pair_rows(x))
        differences.append((3 if seed % 2 else 1) * 1000 / 1024)
    actual = result(rows[::-1], "ZeroCrossing", range(60))
    rng = np.random.default_rng(40918)
    samples = np.array(differences)[rng.integers(60, size=(10000, 60))].mean(axis=1)
    lo, hi = np.percentile(samples, [2.5, 97.5])
    assert actual["status"] == "ok"
    assert actual["delta_mhz"] == pytest.approx(math.fsum(differences) / 60)
    assert actual["low_mhz"] == pytest.approx(lo)
    assert actual["high_mhz"] == pytest.approx(hi)


def test_duplicate_and_changed_input_identity():
    first = pair_rows(trial())
    second = pair_rows(replace(trial(1), signal_sha256=trial().signal_sha256))
    for row in summarize_pairs(first + second, [CASES[1]], [0, 1]):
        assert row["status"] == "withheld" and "duplicate_input" in row["reason"]
    with pytest.raises(ValueError, match="Duplicate score row"):
        summarize_pairs([*first, first[0]], [CASES[1]], [0])
    changed = [dict(r) for r in first]
    changed[0]["signal_sha256"] = trial(1).signal_sha256
    with pytest.raises(ValueError, match="Different inputs"):
        summarize_pairs(changed, [CASES[1]], [0])


def test_reject_malformed_signal_digest():
    rows = [dict(r, signal_sha256="xyz") for r in pair_rows(trial())]
    with pytest.raises(ValueError, match="identity"):
        summarize_pairs(rows, [CASES[1]], [0])
