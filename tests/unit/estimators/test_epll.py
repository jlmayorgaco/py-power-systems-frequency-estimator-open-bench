"""
Unit tests for EPLLEstimator (monophasic/f0_pll/epll.py)

Covers:
  - All seven mandatory estimator tests
  - EPLL-specific: phase tracking, amplitude estimation, impulse recovery
  - Self-description API
  - set_params for mu_theta, mu_A, mu_omega
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.estimators._base import TuningSpec
from openfreqbench.estimators._outputs import EstimatorOutput, EstimatorSpec
from openfreqbench.estimators.monophasic.f0_pll.epll import EPLLEstimator

FS = 10_000.0
F0 = 60.0
T_S = 1.0
N = int(FS * T_S)


def _sine(fs: float = FS, f0: float = F0, n: int = N, A: float = 1.0) -> np.ndarray:
    t = np.arange(n) / fs
    return A * np.sin(2 * np.pi * f0 * t)


def _make_est(**kwargs) -> EPLLEstimator:
    cfg = {"fs": FS}
    cfg.update(kwargs)
    return EPLLEstimator(config=cfg)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Mandatory: instantiation
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_with_default_config():
    e = EPLLEstimator()
    assert e is not None
    assert e._config["fs"] == pytest.approx(10_000.0)


def test_name():
    assert EPLLEstimator.NAME == "EPLL"


def test_family_path():
    assert "f0_pll" in EPLLEstimator.FAMILY_PATH


# ─────────────────────────────────────────────────────────────────────────────
# 2. Mandatory: reset restores initial state
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_initial_state():
    est = _make_est()
    v = _sine()
    for s in v[:500]:
        est.update(float(s))
    est.reset()
    assert abs(est._f_est - F0) < 0.1
    assert est._theta == pytest.approx(0.0)
    assert pytest.approx(1.0) == est._A


def test_reset_clears_sample_counter():
    est = _make_est()
    for s in _sine()[:100]:
        est.update(float(s))
    est.reset()
    assert est._n_samples == 0


# ─────────────────────────────────────────────────────────────────────────────
# 3. Mandatory: update() returns EstimatorOutput
# ─────────────────────────────────────────────────────────────────────────────


def test_step_returns_estimator_output():
    est = _make_est()
    result = est.update(0.5)
    assert isinstance(result, EstimatorOutput)


# ─────────────────────────────────────────────────────────────────────────────
# 4. Mandatory: no NaN
# ─────────────────────────────────────────────────────────────────────────────


def test_step_output_no_nan():
    est = _make_est()
    v = _sine()
    for s in v:
        out = est.update(float(s))
        assert math.isfinite(out.frequency_hz)


def test_no_nan_on_zero_signal():
    est = _make_est()
    for _ in range(200):
        out = est.update(0.0)
        assert math.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# 5. Mandatory: valid range [40, 80] Hz
# ─────────────────────────────────────────────────────────────────────────────


def test_step_output_in_valid_range():
    est = _make_est()
    v = _sine()
    for s in v:
        out = est.update(float(s))
        assert 40.0 <= out.frequency_hz <= 80.0


# ─────────────────────────────────────────────────────────────────────────────
# 6. Mandatory: pure 60 Hz converges
# ─────────────────────────────────────────────────────────────────────────────


def test_pure_60hz_converges():
    est = _make_est()
    v = _sine()
    out = est.run(v)
    L = est.latency_samples + int(0.1 * N)
    steady = out[L:]
    rmse = float(np.sqrt(np.mean((steady - F0) ** 2)))
    assert rmse < 1.0, f"RMSE {rmse:.4f} Hz > 1.0 Hz on pure 60 Hz"


def test_steady_state_converges():
    """After full warm-up, mean frequency should be within 0.5 Hz of nominal."""
    est = _make_est()
    v = _sine(n=N)
    out = est.run(v)
    steady = out[int(0.7 * N) :]
    bias = abs(float(np.mean(steady)) - F0)
    assert bias < 0.5, f"Bias {bias:.4f} Hz exceeds 0.5 Hz"


# ─────────────────────────────────────────────────────────────────────────────
# 7. Mandatory: reproducible with seed
# ─────────────────────────────────────────────────────────────────────────────


def test_mc_reproducible_with_seed():
    rng = np.random.default_rng(42)
    t = np.linspace(0, 0.5, int(FS * 0.5))
    v = np.sin(2 * np.pi * F0 * t) + rng.normal(0, 0.01, len(t))

    e1 = EPLLEstimator(config={"fs": FS})
    e2 = EPLLEstimator(config={"fs": FS})
    out1 = e1.run(v.copy())
    out2 = e2.run(v.copy())
    np.testing.assert_array_equal(out1, out2)


# ─────────────────────────────────────────────────────────────────────────────
# EPLL-specific: phase tracking
# ─────────────────────────────────────────────────────────────────────────────


def test_phase_rad_is_finite():
    est = _make_est()
    v = _sine()
    out = None
    for s in v:
        out = est.update(float(s))
    assert math.isfinite(out.phase_rad)


def test_phase_in_range():
    """Phase estimate must stay in [0, 2π)."""
    est = _make_est()
    v = _sine()
    for s in v:
        out = est.update(float(s))
        assert 0.0 <= out.phase_rad < 2 * math.pi


def test_amplitude_pu_positive_after_warmup():
    """Amplitude estimate should be positive after lock."""
    est = _make_est()
    v = _sine(A=1.0)
    out = None
    for s in v:
        out = est.update(float(s))
    assert out.amplitude_pu > 0.0


def test_amplitude_pu_converges_to_true():
    """Amplitude estimate should converge near true amplitude (1.0 pu)."""
    est = _make_est()
    v = _sine(A=1.0)
    out = None
    for s in v:
        out = est.update(float(s))
    assert abs(out.amplitude_pu - 1.0) < 0.2


# ─────────────────────────────────────────────────────────────────────────────
# EPLL-specific: impulse recovery
# ─────────────────────────────────────────────────────────────────────────────


def test_frequency_stays_in_range_after_impulse():
    """After a spike 10x signal amplitude, frequency must stay in [40, 80] Hz."""
    est = _make_est()
    v = _sine(n=int(3 * FS / F0))
    for s in v:
        est.update(float(s))
    est.update(10.0)  # impulse
    out = est.update(0.0)
    assert 40.0 <= out.frequency_hz <= 80.0


# ─────────────────────────────────────────────────────────────────────────────
# EPLL-specific: run() batch
# ─────────────────────────────────────────────────────────────────────────────


def test_run_output_length():
    est = _make_est()
    v = _sine()
    out = est.run(v)
    assert len(out) == len(v)


def test_run_no_nan_after_latency():
    est = _make_est()
    v = _sine()
    out = est.run(v)
    L = est.latency_samples
    assert np.all(np.isfinite(out[L:])), "NaN/inf after latency window"


def test_latency_positive():
    est = _make_est()
    assert est.latency_samples > 0


# ─────────────────────────────────────────────────────────────────────────────
# EPLL-specific: valid flag
# ─────────────────────────────────────────────────────────────────────────────


def test_valid_false_before_warmup():
    est = _make_est()
    out = est.update(0.0)
    assert out.valid is False


def test_valid_true_after_warmup():
    est = _make_est()
    v = _sine()
    out = None
    for s in v:
        out = est.update(float(s))
    assert out.valid is True


# ─────────────────────────────────────────────────────────────────────────────
# Self-description API
# ─────────────────────────────────────────────────────────────────────────────


def test_spec_type():
    assert isinstance(EPLLEstimator.spec(), EstimatorSpec)


def test_tuning_spec_type():
    assert isinstance(EPLLEstimator.tuning_spec(), TuningSpec)


def test_tuning_spec_has_mu_theta():
    names = {p.name for p in EPLLEstimator.tuning_ranges()}
    assert "mu_theta" in names


def test_tuning_spec_has_mu_A():
    names = {p.name for p in EPLLEstimator.tuning_ranges()}
    assert "mu_A" in names


def test_tuning_spec_has_mu_omega():
    names = {p.name for p in EPLLEstimator.tuning_ranges()}
    assert "mu_omega" in names


def test_descriptor_keys():
    desc = EPLLEstimator.descriptor()
    for key in (
        "name",
        "family",
        "family_path",
        "complexity",
        "latency_type",
        "suggested_objective",
        "tuning_params",
    ):
        assert key in desc


# ─────────────────────────────────────────────────────────────────────────────
# set_params
# ─────────────────────────────────────────────────────────────────────────────


def test_set_params_mu_theta():
    est = _make_est()
    est.set_params(mu_theta=100.0)
    assert est._mu_theta == pytest.approx(100.0)


def test_set_params_mu_A():
    est = _make_est()
    est.set_params(mu_A=1.0)
    assert est._mu_A == pytest.approx(1.0)


def test_set_params_mu_omega():
    est = _make_est()
    est.set_params(mu_omega=2000.0)
    assert est._mu_omega == pytest.approx(2000.0)
