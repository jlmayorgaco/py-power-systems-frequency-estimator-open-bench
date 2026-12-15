"""Evaluation rules can be changed without rerunning estimators."""

from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest

from openfreqbench.application.paired import BlockMethod, EventCase, run_paired
from openfreqbench.application.protocol import EvaluationProtocol, rescore, score
from openfreqbench.metrics.event_windows import Window, event_windows, score_window


def case(event_s=0.2):
    t = np.arange(10000) / 10000
    return EventCase(
        "test",
        7,
        10000,
        60,
        event_s,
        t,
        np.ones_like(t),
        np.full_like(t, 60),
    )


def test_default_scores_match_window_metric():
    c = case()
    y = 60 + np.sin(c.t_s)
    valid = np.ones(y.shape, dtype=bool)
    protocol = EvaluationProtocol.event(c.nominal_hz)
    actual = score(c, y, valid, protocol)
    expected = tuple(
        score_window(
            y,
            c.reference_hz,
            valid=valid,
            fs_hz=c.fs_hz,
            event_s=c.event_s,
            window=w,
        )
        for w in event_windows(c.nominal_hz)
    )
    assert actual == expected
    with pytest.raises(FrozenInstanceError):
        protocol.mode = "absolute"


def test_rescore_changes_window_without_running_methods():
    calls = []

    def compute(v, fs, nominal):
        calls.append(1)
        return np.full_like(v, nominal + 1), np.ones(v.shape, dtype=bool)

    methods = [BlockMethod(name, "test", compute) for name in ("a", "b")]
    trial = next(run_paired(lambda _: case(), methods, [7]))
    assert len(calls) == 2
    result = rescore(trial, EvaluationProtocol.event(60, window_ms=50))
    assert len(calls) == 2
    assert result.case is trial.case and result.signal_sha256 == trial.signal_sha256
    for old, new in zip(trial.predictions, result.predictions, strict=True):
        assert new.frequency_hz is old.frequency_hz and new.valid is old.valid
        assert old.scores[1].expected == 1000
        assert (new.scores[1].key, new.scores[1].expected, new.scores[1].rmse_hz) == (
            "50ms",
            500,
            1,
        )


def test_absolute_window_without_event_and_event_mode_rejects_it():
    c = case(event_s=None)
    y = np.full(c.t_s.shape, 62.0)
    valid = np.ones(y.shape, dtype=bool)
    protocol = EvaluationProtocol.stationary(0.1, 0.2)
    (result,) = score(c, y, valid, protocol)
    assert (result.expected, result.status, result.rmse_hz) == (1000, "ok", 2)
    with pytest.raises(ValueError, match="event_s"):
        score(c, y, valid, EvaluationProtocol.event(60))
    (shifted,) = score(case(event_s=0.5), y, valid, protocol)
    assert shifted == result


@pytest.mark.parametrize(
    "changes",
    [
        {"version": 2},
        {"mode": "unknown"},
        {"grid": "irregular"},
        {"coverage": "partial"},
        {"windows": ()},
        {"windows": (Window("x", 0, 1), Window("x", 1, 2))},
    ],
)
def test_reject_unsupported_protocol(changes):
    with pytest.raises(ValueError):
        replace(EvaluationProtocol.event(60), **changes)


@pytest.mark.parametrize("width", [0, -1, np.nan, np.inf])
def test_reject_invalid_window_width(width):
    with pytest.raises(ValueError):
        EvaluationProtocol.event(60, window_ms=width)


def test_invalid_mask_and_shape_fail_before_scoring():
    c = case()
    p = EvaluationProtocol.event(60)
    with pytest.raises(ValueError, match="boolean"):
        score(c, c.reference_hz, np.ones(c.t_s.shape, dtype=int), p)
    with pytest.raises(ValueError, match="boolean"):
        score(c, c.reference_hz, np.ones(10, dtype=bool), p)
