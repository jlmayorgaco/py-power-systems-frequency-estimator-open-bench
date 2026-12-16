"""Coverage and missing-output diagnostics using portable synthetic traces."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.metrics.event_windows import Window, score_window

FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "prony"
WINDOW = Window("100ms", 0.0, 0.1)


def _trace(name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float]:
    with (FIXTURE_DIR / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    estimate = np.array([float(row["estimate_hz"]) for row in rows])
    reference = np.array([float(row["reference_hz"]) for row in rows])
    valid = np.array([row["valid"] == "true" for row in rows], dtype=bool)
    manifest = json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))
    return estimate, reference, valid, manifest["sampling_rate_hz"], manifest["event_s"]


def _score(name: str):
    estimate, reference, valid, fs_hz, event_s = _trace(name)
    return score_window(
        estimate,
        reference,
        valid=valid,
        fs_hz=fs_hz,
        event_s=event_s,
        window=WINDOW,
    )


def test_complete_trace_has_expected_coverage_and_error():
    score = _score("complete")
    assert (score.status, score.expected, score.observed, score.valid) == (
        "ok",
        100,
        100,
        100,
    )
    assert score.rmse_hz == pytest.approx(0.1)
    assert score.peak_hz == pytest.approx(0.1)


def test_partial_trace_retains_counts_and_withholds_metric():
    score = _score("partial")
    assert (score.status, score.expected, score.observed, score.valid) == (
        "invalid",
        100,
        100,
        60,
    )
    assert score.rmse_hz is None
    assert score.peak_hz is None


def test_no_coverage_stays_invalid_with_no_rmse():
    score = _score("none")
    assert (score.status, score.expected, score.observed, score.valid) == (
        "invalid",
        100,
        100,
        0,
    )
    assert score.rmse_hz is None
    assert score.peak_hz is None


def test_missing_observations_and_reference_keep_distinct_statuses():
    estimate, reference, valid, fs_hz, event_s = _trace("complete")
    truncated = score_window(
        estimate[:40],
        reference[:40],
        valid=valid[:40],
        fs_hz=fs_hz,
        event_s=event_s,
        window=WINDOW,
    )
    no_reference = score_window(
        estimate,
        None,
        valid=valid,
        fs_hz=fs_hz,
        event_s=event_s,
        window=WINDOW,
    )
    assert (
        truncated.status,
        truncated.expected,
        truncated.observed,
        truncated.valid,
    ) == (
        "incomplete",
        100,
        40,
        40,
    )
    assert truncated.rmse_hz is None
    assert no_reference.status == "no_reference"
    assert no_reference.rmse_hz is None


def test_aggregation_rejects_missing_scores_instead_of_filling_zero():
    complete, partial = _score("complete"), _score("partial")
    naive_zero_filled_mean = np.mean([complete.rmse_hz or 0.0, partial.rmse_hz or 0.0])
    assert naive_zero_filled_mean < complete.rmse_hz

    scores = (complete, partial)
    with pytest.raises(ValueError, match="complete valid coverage"):
        _aggregate_complete(scores)


def _aggregate_complete(scores) -> float:
    """Refuse to summarize partial or absent windows as a performance score."""
    if any(score.status != "ok" or score.rmse_hz is None for score in scores):
        raise ValueError("Aggregation requires complete valid coverage")
    return float(np.mean([score.rmse_hz for score in scores]))


def test_silent_prony_has_no_coverage_and_fixtures_remain_synthetic():
    assert not EstimatorRegistry.is_scaffold("Prony")
    estimator = EstimatorRegistry.build("Prony")
    outputs = [estimator.update(0.0) for _ in range(1_000)]
    score = score_window(
        np.array([result.frequency_hz for result in outputs]),
        np.full(len(outputs), 60.0),
        valid=np.array([result.valid for result in outputs]),
        fs_hz=10_000.0,
        event_s=0.0,
        window=WINDOW,
    )
    assert (score.status, score.valid, score.rmse_hz) == ("invalid", 0, None)
    manifest = json.loads((FIXTURE_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["fixture_type"].startswith("synthetic")
    assert "not P03 observations" in manifest["fixture_type"]
