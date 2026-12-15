"""Unit tests for the G1 E1 pure 50 Hz scenario."""

from __future__ import annotations

import numpy as np

from openfreqbench.scenarios.g1.e1_pure_50hz import G1_E1_Pure_50Hz


def test_build_returns_correct_shape():
    sc = G1_E1_Pure_50Hz(fs_hz=10_000.0, T_s=1.0)
    out = sc.build()
    n = int(sc.fs_hz * sc.T_s)
    assert out.v.shape == (n, 1)
    assert out.f_true.shape == (n,)
    np.testing.assert_allclose(out.t, np.arange(n) / sc.fs_hz)


def test_f_true_is_50hz():
    sc = G1_E1_Pure_50Hz(fs_hz=10_000.0, T_s=1.0)
    out = sc.build()
    assert out.scenario_id == "G1_E1_Pure_50Hz"
    assert out.meta["schema"]["f_nom_hz"] == 50.0
    assert out.f_nom_hz == 50.0
    np.testing.assert_allclose(out.f_true, 50.0)
    # Include the final sample interval when measuring the full record.
    cycles = (out.phi[-1] - out.phi[0]) / (2 * np.pi) + 50.0 / sc.fs_hz
    np.testing.assert_allclose(cycles, 50.0 * sc.T_s)
    np.testing.assert_allclose(out.v[:, 0], sc.A0 * np.sin(2 * np.pi * 50.0 * out.t))


def test_set_montecarlo_seed():
    sc = G1_E1_Pure_50Hz(fs_hz=10_000.0, T_s=0.5)
    tuned = sc.set_montecarlo_tuning({"seed": 42})
    out1 = tuned.build()
    out2 = sc.set_montecarlo_tuning({"seed": 42}).build()
    assert out1.seed == out1.meta["schema"]["seed"] == 42
    np.testing.assert_allclose(out1.v, out2.v)
