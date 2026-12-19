"""Pruebas sintéticas del ejecutor sin consumir semillas de confirmación."""

import numpy as np
import pytest
from scripts.holdout260 import (
    analytic_roots,
    interval,
    make_signal,
    metrics,
    paired,
    summarize,
)


def test_signal_roots_and_reproducibility():
    v, ref, phase, start = make_signal(10000, 60, "nominal", 80.1, 123, "clean")
    v2, _, _, _ = make_signal(10000, 60, "nominal", 80.1, 123, "clean")
    np.testing.assert_equal(v, v2)
    assert start == 60 and ref[1999] == 60 and ref[2000] == 80.1
    roots = analytic_roots(10000, len(v), phase, start, 80.1, 0.2)
    assert roots
    for sample, pol in roots:
        t = sample / 10000
        cycles = phase / (2 * np.pi) + 60 * min(t, 0.2) + 80.1 * max(0, t - 0.2)
        assert abs(2 * cycles - round(2 * cycles)) < 1e-8
        assert pol == ("up" if round(2 * cycles) % 2 == 0 else "down")


def test_negative_control_and_shared_gate():
    v, ref, phase, start = make_signal(10000, 60, "nominal", 80.1, 124, "gaussian40")
    frozen, stats = metrics(v, ref, phase, start, 80.1, 10000, "frozen", 0.2, 60)
    assert stats["fresh"] == 0 and np.all(frozen == 60)
    assert summarize(frozen, ref, 2000)["rmse_hz"] == pytest.approx(20.1)
    x = np.ones(100)
    y = x.copy()
    y[:6] = np.nan
    count, delta = paired(x, y, x, 0, {"coverage_min": 0.95})
    assert count == 94 and delta is None
    assert interval([1.0] * 56, {"min_pairs": 57}) == (None, None, None)


def test_clean_spacing_alias():
    v, ref, phase, start = make_signal(10000, 60, "nominal", 80.1, 125, "clean")
    hz, stats = metrics(v, ref, phase, start, 80.1, 10000, "spacing", 0.2, 60)
    assert np.nanmedian(hz[-500:]) == pytest.approx(40.05, abs=0.001)
    assert stats["fresh"] > 0
