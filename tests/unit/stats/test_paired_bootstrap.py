"""Paired bootstrap operates on complete seed pairs from CSV rows."""

import json

import pytest

from openfreqbench.stats import paired_bootstrap
from openfreqbench.stats.paired_bootstrap import bootstrap_rows


def row(seed, method, rmse, key="50ms", status="ok", digest=None):
    return {
        "seed": str(seed),
        "method": method,
        "key": key,
        "status": status,
        "rmse_hz": str(rmse),
        "scenario": "fixture",
        "signal_sha256": str(seed) if digest is None else digest,
    }


def paired(seed, difference, key="50ms"):
    return [
        row(seed, "EKF_Freq", 10 + difference, key),
        row(seed, "ZeroCrossing", 10, key),
    ]


def test_mean_sign_interval_and_reproducibility():
    rows = [r for s in (1, 2, 3) for r in paired(s, s)]
    rows += [r for s in (1, 2, 3) for r in paired(s, -s, "1cy")]
    result = bootstrap_rows(rows, [1, 2, 3], seed=42, n_resamples=1000)
    assert result == bootstrap_rows(rows[::-1], [3, 2, 1], seed=42, n_resamples=1000)
    assert result["50ms"]["mean_hz"] == 2
    assert result["1cy"]["mean_hz"] == -2
    assert result["50ms"]["low_hz"] <= 2 <= result["50ms"]["high_hz"]
    assert (
        result["50ms"]["planned"],
        result["50ms"]["observed"],
        result["50ms"]["eligible"],
    ) == (
        3,
        3,
        3,
    )
    json.dumps(result, allow_nan=False)


def test_missing_invalid_and_mismatched_pairs_keep_denominators():
    rows = paired(1, 1)
    rows += [row(2, "EKF_Freq", 1)]
    rows += [row(3, "EKF_Freq", "nan"), row(3, "ZeroCrossing", 0)]
    rows += [row(4, "EKF_Freq", 1, status="invalid"), row(4, "ZeroCrossing", 0)]
    rows += [row(5, "EKF_Freq", 1, digest="a"), row(5, "ZeroCrossing", 0, digest="b")]
    result = bootstrap_rows(rows, [1, 2, 3, 4, 5])["50ms"]
    assert (result["planned"], result["observed"], result["eligible"]) == (5, 4, 1)
    assert result["mean_hz"] == 1
    assert result["low_hz"] is result["high_hz"] is None
    assert result["excluded"] == {
        "missing_pair": 1,
        "nonfinite_rmse": 1,
        "status": 1,
        "identity_mismatch": 1,
    }
    json.dumps(result, allow_nan=False)


def test_no_eligible_and_empty_rows():
    result = bootstrap_rows([row(1, "EKF_Freq", "")], [1])["50ms"]
    assert result["mean_hz"] is result["low_hz"] is result["high_hz"] is None
    assert bootstrap_rows([], [1]) == {}


def test_duplicate_rows_and_seeds_rejected():
    with pytest.raises(ValueError, match="Duplicate row"):
        bootstrap_rows(paired(1, 1) * 2, [1])
    with pytest.raises(ValueError, match="distinct"):
        bootstrap_rows([], [1, 1])
    with pytest.raises(ValueError, match="Unexpected seed"):
        bootstrap_rows(paired(2, 1), [1])


@pytest.mark.parametrize(
    "kwargs",
    [{"seed": -1}, {"n_resamples": 0}, {"n_resamples": True}],
)
def test_invalid_bootstrap_parameters(kwargs):
    with pytest.raises(ValueError):
        bootstrap_rows([], [1], **kwargs)


def test_small_batches_preserve_constant_difference(monkeypatch):
    monkeypatch.setattr(paired_bootstrap, "_MAX_DRAWS", 2)
    rows = [r for s in range(5) for r in paired(s, 2)]
    result = bootstrap_rows(rows, list(range(5)), n_resamples=25)["50ms"]
    assert (result["mean_hz"], result["low_hz"], result["high_hz"]) == (2, 2, 2)
