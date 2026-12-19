"""Regression checks for preregistration, missingness and matched support."""

import numpy as np
import pytest
from scripts import check212 as independent, kalman212 as k
from scripts.reduce212 import delta, paired, summarize


def test_disjoint_frozen_inputs_and_independent_reconstruction():
    assert k.identity()["protocol"] == k.LOCK
    assert not set(k.seeds("calibration")) & set(k.seeds("validation"))
    for cell in k.CONDITIONS:
        v, truth, peak = k.inputs(*cell, 512600)
        x, f, b = independent.signal(*cell, 512600)
        np.testing.assert_array_equal(x, v)
        np.testing.assert_array_equal(f, truth)
        assert b == peak and np.isscalar(b)
        assert k.measure(f, np.ones_like(v), truth, peak, "")["rmse_hz"] == 0


def test_rms_cannot_see_current_sample():
    v = np.ones(5000)
    a = k.rms_amplitude(v, 50)
    v[200:] = 0
    b = k.rms_amplitude(v, 50)
    np.testing.assert_array_equal(a[:201], b[:201])
    assert b[199] == 1 and b[200] == pytest.approx(np.sqrt(2))
    assert a[201] != b[201] and b[400] == 0.001


def test_calibration_selection_rejects_contamination_and_duplicates():
    table = [
        dict(
            nominal=n,
            slope=s,
            noise=z,
            seed=i,
            arm="rms",
            method=m,
            q=q,
            r=r,
            loss_hz=1.0,
        )
        for n, s, z in k.CONDITIONS
        for i in k.seeds("calibration")
        for m in k.METHODS
        for q, r in k.GRID
    ]
    assert k.select(table)["UKF"] == dict(q=0.05, r=0.01)
    with pytest.raises(ValueError):
        k.select([*table, table[0]])
    table[0]["seed"] = 512600
    with pytest.raises(ValueError):
        k.select(table)


def test_common_mask_and_performance_floor():
    y = np.ones(3000)
    b = np.ones(3000)
    y[:150] = np.nan
    b[-150:] = np.nan
    assert delta(y, b, np.zeros_like(b)) is None
    b[-150:] = 2.0
    assert delta(y, b, np.zeros_like(b)) < 0
    assert paired([0.0] * 56)["delta_hz"] is None
    assert paired([0.0] * 57)["delta_hz"] == 0


def test_missingness_and_settling_exclude_invalid_slots():
    y = np.zeros(5000)
    y[2000:2201] = np.nan
    result = k.measure(y, np.ones_like(y), np.zeros_like(y), 1.0, "")
    assert result["status"] == "invalid" and result["settling_ms"] == 20.1
    assert result["loss_hz"] == pytest.approx(40 * np.sqrt(201 / 3000))
    assert summarize([result])["settled"] == 0
    assert k.first_settled(np.zeros(199)) is None
    assert k.first_settled(np.ones(200) * 0.1) == 0
    assert k.first_settled(np.full(200, np.nan)) is None


@pytest.mark.parametrize("method", k.METHODS)
def test_production_arms_actually_consume_prior_amplitude(method):
    v, _, _ = k.inputs(60, 0, "clean", 512100)
    for rms in [False, True]:
        y, amp, failure = k.predict(
            method,
            1.0,
            0.01,
            v[:500],
            k.rms_amplitude(v[:500], 60) if rms else None,
        )
        expected = independent.amplitude_history(v, 60, rms)
        np.testing.assert_allclose(amp, expected[:500], atol=2e-12, rtol=0)
        assert not failure
        assert np.isnan(y[:333]).all()
