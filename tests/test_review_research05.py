"""Controles independientes de la revisión del flujo investigador."""

from dataclasses import replace
import hashlib
import math

import numpy as np
import pytest

from openfreqbench.adapters.research_method import load_method
from openfreqbench.application.research_types import CASES, FS_HZ, Trial
from openfreqbench.metrics.research import score_trial, summarize


def test_selective_missingness_can_reverse_effect():
    # 40 of 1000 difficult samples are removed, within the 95% gate.
    t = np.arange(20000) / FS_HZ
    ref = np.full(t.size, 60.0)
    pred = np.stack([ref + 0.001, ref + 0.002, ref + 0.003])
    pred[0, 5000:5040] = 61.0
    trial = Trial(
        CASES[0],
        0,
        hashlib.sha256(b"one").hexdigest(),
        t,
        np.zeros_like(t),
        ref,
        pred,
        (None, None, None),
    )
    full = next(
        r
        for r in summarize(score_trial(trial), [CASES[0]], [0])
        if r["window"] == "100ms"
    )
    pred[0, 5000:5040] = np.nan
    partial = next(
        r
        for r in summarize(
            score_trial(replace(trial, predictions=pred)),
            [CASES[0]],
            [0],
        )
        if r["window"] == "100ms"
    )
    assert full["delta_mhz"] > 0
    assert partial["delta_mhz"] == pytest.approx(-1)
    assert partial["min_coverage"] == pytest.approx(960 / 1000)


def test_independent_paired_arithmetic():
    t = np.arange(20000) / FS_HZ
    ref = np.full(t.size, 60.0)
    pred = np.stack([ref.copy(), ref.copy(), ref.copy()])
    pred[0, 5000:6000] += 0.004
    pred[1, 5000:6000] += 0.002
    pred[2, 5000:6000] += 0.006
    pred[2, 5000:5010] = np.nan
    trial = Trial(
        CASES[0],
        0,
        hashlib.sha256(b"two").hexdigest(),
        t,
        np.zeros_like(t),
        ref,
        pred,
        (None, None, None),
    )
    rows = score_trial(trial)
    window = [r for r in rows if r["window"] == "100ms"]
    # Scalar arithmetic uses the shared 990 samples and a known constant bias.
    expected = [
        1000 * math.sqrt(sum(d * d for _ in range(990)) / 990)
        for d in (0.004, 0.002, 0.006)
    ]
    assert [r["rmse_mhz"] for r in window] == pytest.approx(expected, abs=1e-8)
    assert [r["common"] for r in window] == [990] * 3


def test_offline_can_read_future_but_streaming_is_classified(tmp_path):
    path = tmp_path / "future.py"
    path.write_text("def estimate(t, v): return v[::-1].copy()", encoding="utf8")
    method = load_method(path)
    t = np.arange(4) / 10
    assert method.mode == "offline"
    np.testing.assert_equal(method.predict(t, np.arange(4.0), 10, 60), [3, 2, 1, 0])
