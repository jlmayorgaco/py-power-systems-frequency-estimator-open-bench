"""Tests for the standalone Prony reconstruction."""

import json

import numpy as np
import pytest
from scripts.outlier_prony import diagnose_prony


def signal(sag=False, perturb=0.0):
    t = np.arange(4001) / 10000
    x = np.cos(2 * np.pi * 60 * t + 0.37)
    if sag:
        x[2000:] *= 0.75
    return x + perturb * np.cos(2 * np.pi * 91 * t)


def test_sag_selector_and_order():
    d = diagnose_prony(signal(sag=True), 2069)
    assert (d["p03_end"], d["registry_end"]) == (2069, 2047)
    p = d["p03"]
    assert p["radius_hz"] == pytest.approx(110.72387265, abs=1e-6)
    assert p["energy_hz"] == pytest.approx(59.95344552, abs=1e-6)
    assert p["eligible_count"] == 2
    eligible = [r for r in p["poles"] if r["eligible"]]
    radial = max(eligible, key=lambda r: r["radius"])
    energetic = max(eligible, key=lambda r: r["fitted_power"])
    assert radial["fitted_power"] < energetic["fitted_power"] / 100
    assert d["p03_order2"]["radius_hz"] == pytest.approx(60, abs=0.1)
    assert d["registry"]["hz"] == pytest.approx(60.18299117, abs=1e-6)
    json.dumps(d, allow_nan=False)


def test_nominal_single_candidate_is_not_selector_evidence():
    d = diagnose_prony(signal(), 2069)
    assert d["p03"]["eligible_count"] == 1
    assert d["p03"]["radius_hz"] == d["p03"]["energy_hz"]
    assert d["p03"]["radius_hz"] == pytest.approx(60, abs=1e-4)
    assert d["registry"]["hz"] == pytest.approx(60, abs=1e-4)


def test_nearly_rank_deficient_tone_and_zero():
    d = diagnose_prony(signal(perturb=1e-10), 2069)
    assert d["p03"]["rank"] == 2
    assert d["p03"]["radius_hz"] == pytest.approx(60, abs=1e-4)
    z = diagnose_prony(np.zeros(4001), 2069)
    assert z["p03"]["radius_hz"] is None
    assert z["registry"]["hz"] is None
    json.dumps(z, allow_nan=False)


def test_window_and_solver_are_separate():
    d = diagnose_prony(signal(sag=True), 2069)
    assert d["p03_at_registry_end"]["radius_hz"] == pytest.approx(60.1192, abs=0.001)
    assert d["p03_long_at_own_end"]["radius_hz"] == pytest.approx(105.5412, abs=0.001)
    assert d["p03_on_registry_window"]["radius_hz"] > 100
    assert d["p03_on_registry_window"]["energy_hz"] == pytest.approx(60, abs=0.1)
    assert d["registry_on_p03_window"]["hz"] == pytest.approx(60, abs=0.1)


def test_invalid_inputs():
    with pytest.raises(ValueError):
        diagnose_prony(np.zeros(500), 499)
    x = signal()
    x[100] = np.nan
    with pytest.raises(ValueError):
        diagnose_prony(x, 2069)
