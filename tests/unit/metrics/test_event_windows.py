"""Tests for event-relative frequency scoring."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from openfreqbench.metrics.event_windows import Window, event_windows, score_window


@pytest.mark.parametrize(("nominal", "cycle_count"), [(50, 200), (60, 167)])
def test_standard_windows(nominal, cycle_count):
    windows = event_windows(nominal)
    assert [w.key for w in windows] == ["1cy", "100ms", "150-500ms"]
    assert [(w.start_s, w.stop_s) for w in windows] == [
        (0, 1 / nominal),
        (0, 0.1),
        (0.15, 0.5),
    ]
    signal = np.full(10000, nominal, dtype=float)
    scores = [
        score_window(
            signal,
            signal,
            valid=np.ones(10000, bool),
            fs_hz=10000,
            event_s=0.2,
            window=w,
        )
        for w in windows
    ]
    assert [s.expected for s in scores] == [cycle_count, 1000, 3500]
    assert all(s.status == "ok" and s.rmse_hz == 0 for s in scores)
    with pytest.raises(FrozenInstanceError):
        windows[0].key = "changed"


def test_non_aligned_event_and_exact_errors():
    reference = np.full(12, 50.0)
    estimate = reference.copy()
    estimate[2:5] += [3, -4, 0]
    score = score_window(
        estimate,
        reference,
        valid=np.ones(12, bool),
        fs_hz=10,
        event_s=0.11,
        window=Window("test", 0, 0.39),
    )
    assert (score.status, score.expected, score.observed, score.valid) == (
        "ok",
        3,
        3,
        3,
    )
    assert score.rmse_hz == pytest.approx(np.sqrt(25 / 3))
    assert score.peak_hz == 4


def test_exact_grid_boundaries_ignore_roundoff():
    signal = np.ones(20)
    score = score_window(
        signal,
        signal,
        valid=np.ones(20, bool),
        fs_hz=10,
        event_s=0.1,
        window=Window("test", 0.2, 0.5),
    )
    assert score.expected == 3


@pytest.mark.parametrize("problem", ["mask", "nan", "inf"])
def test_invalid_prediction_never_scores(problem):
    estimate = np.ones(10)
    reference = np.ones(10)
    mask = np.ones(10, bool)
    if problem == "mask":
        mask[2] = False
    else:
        estimate[2] = np.nan if problem == "nan" else np.inf
    score = score_window(
        estimate,
        reference,
        valid=mask,
        fs_hz=10,
        event_s=0,
        window=Window("test", 0, 0.5),
    )
    assert (score.status, score.expected, score.observed, score.valid) == (
        "invalid",
        5,
        5,
        4,
    )
    assert score.rmse_hz is score.peak_hz is None


@pytest.mark.parametrize("missing", [True, False])
def test_missing_reference(missing):
    signal = np.ones(10)
    reference = None if missing else np.full(10, np.nan)
    score = score_window(
        signal,
        reference,
        valid=np.ones(10, bool),
        fs_hz=10,
        event_s=0,
        window=Window("test", 0, 0.5),
    )
    assert score.status == "no_reference"
    assert score.valid == 0
    assert score.rmse_hz is score.peak_hz is None


@pytest.mark.parametrize(("event", "observed"), [(0.8, 2), (1.0, 0), (2.0, 0)])
def test_truncated_or_empty_window(event, observed):
    signal = np.ones(10)
    score = score_window(
        signal,
        signal,
        valid=np.ones(10, bool),
        fs_hz=10,
        event_s=event,
        window=Window("test", 0, 0.5),
    )
    assert (score.status, score.expected, score.observed, score.valid) == (
        "incomplete",
        5,
        observed,
        observed,
    )
    assert score.rmse_hz is score.peak_hz is None


def test_no_grid_points_is_incomplete():
    signal = np.ones(10)
    score = score_window(
        signal,
        signal,
        valid=np.ones(10, bool),
        fs_hz=10,
        event_s=0.01,
        window=Window("tiny", 0, 0.01),
    )
    assert score.status == "incomplete"
    assert score.expected == 0


@pytest.mark.parametrize("value", [0, -1, np.nan, np.inf])
def test_invalid_rates(value):
    with pytest.raises(ValueError):
        event_windows(value)
    with pytest.raises(ValueError):
        score_window(
            [1],
            [1],
            valid=[True],
            fs_hz=value,
            event_s=0,
            window=Window("w", 0, 1),
        )


@pytest.mark.parametrize("event", [-1, np.nan, np.inf])
def test_invalid_event(event):
    with pytest.raises(ValueError):
        score_window(
            [1],
            [1],
            valid=[True],
            fs_hz=1,
            event_s=event,
            window=Window("w", 0, 1),
        )


@pytest.mark.parametrize(
    ("estimate", "reference", "mask"),
    [
        ([[1]], [1], [True]),
        ([1], [[1]], [True]),
        ([1], [1, 2], [True]),
        ([1], [1], [[True]]),
        ([1], [1], [1]),
    ],
)
def test_invalid_arrays(estimate, reference, mask):
    with pytest.raises(ValueError):
        score_window(
            estimate,
            reference,
            valid=mask,
            fs_hz=1,
            event_s=0,
            window=Window("w", 0, 1),
        )


@pytest.mark.parametrize(
    ("start", "stop"),
    [(-1, 1), (1, 1), (2, 1), (0, np.inf), (np.nan, 1)],
)
def test_invalid_window(start, stop):
    with pytest.raises(ValueError):
        Window("w", start, stop)
