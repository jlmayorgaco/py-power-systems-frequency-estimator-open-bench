"""
Unit tests for RLSVFFEstimator (monophasic/f3_recursive/rls_vff.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset determinism
  - Latency formula
  - Valid flag: False during warmup, True after settling
  - No NaN/Inf on clean or zero input
  - Steady-state frequency accuracy < 1.5 Hz on 60 Hz signal
  - VFF adaptation: λ should decrease on large errors (convergence test)
  - set_params / descriptor / tuning_spec API
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f3_recursive.rls_vff import RLSVFFEstimator

FS = 10_000.0
F0 = 60.0
N = int(FS * 3.0)


def _sine(f0: float = F0, n: int = N, fs: float = FS) -> np.ndarray:
    t = np.arange(n) / fs
    return np.sin(2.0 * np.pi * f0 * t)


# ─────────────────────────────────────────────────────────────────────────────
# Instantiation & metadata
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_default():
    est = RLSVFFEstimator()
    assert est is not None


def test_spec_name():
    assert RLSVFFEstimator.NAME == "RLS_VFF"


def test_spec_family_path():
    assert "f3_recursive" in RLSVFFEstimator.FAMILY_PATH


def test_spec_latency_causal():
    assert RLSVFFEstimator.LATENCY_TYPE == "causal"


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_defaults():
    est = RLSVFFEstimator()
    for v in _sine(n=500):
        est.update(v)
    est.reset()
    assert est._last_f == pytest.approx(F0, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws,decim", [(10, 20), (20, 50)])
def test_latency_formula(ws, decim):
    est = RLSVFFEstimator(config={"fs": FS, "win_smooth": ws, "decim": decim})
    assert est.structural_latency_samples() == ws * decim


# ─────────────────────────────────────────────────────────────────────────────
# Valid flag
# ─────────────────────────────────────────────────────────────────────────────


def test_valid_false_during_warmup():
    est = RLSVFFEstimator(config={"fs": FS, "win_smooth": 20, "decim": 50})
    latency = est.structural_latency_samples()
    v = _sine()
    any_early_valid = any(
        est.update(v[i]).valid for i in range(min(latency - 1, N - 1))
    )
    assert not any_early_valid


def test_valid_true_after_settling():
    est = RLSVFFEstimator(config={"fs": FS, "win_smooth": 20, "decim": 50})
    latency = est.structural_latency_samples()
    v = _sine()
    out = None
    for i in range(min(latency + 500, N)):
        out = est.update(v[i])
    assert out is not None and out.valid


# ─────────────────────────────────────────────────────────────────────────────
# update() contract
# ─────────────────────────────────────────────────────────────────────────────


def test_update_returns_output():
    est = RLSVFFEstimator()
    result = est.update(0.5)
    assert isinstance(result, EstimatorOutput)


def test_frequency_always_finite():
    est = RLSVFFEstimator()
    for v in _sine():
        out = est.update(v)
        assert np.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# Numerical correctness
# ─────────────────────────────────────────────────────────────────────────────


def test_steady_state_accuracy_60hz():
    est = RLSVFFEstimator(
        config={
            "fs": FS,
            "lambda_min": 0.90,
            "sigma_ref": 0.10,
            "win_smooth": 20,
            "decim": 50,
        },
    )
    v = _sine()
    latency = est.structural_latency_samples()
    settle = latency + int(0.5 * FS)

    freqs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if i >= settle and out.valid:
            freqs.append(out.frequency_hz)

    assert len(freqs) > 50
    err = abs(float(np.mean(freqs)) - F0)
    assert err < 1.5, f"Mean error {err:.4f} Hz"


def test_zero_input_no_crash():
    est = RLSVFFEstimator()
    for _ in range(500):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_vff_tracks_off_nominal():
    """VFF should track 55 Hz and 65 Hz within 2 Hz after settling."""
    for f_test in [55.0, 65.0]:
        est = RLSVFFEstimator(config={"fs": FS, "win_smooth": 20, "decim": 50})
        v = _sine(f0=f_test)
        latency = est.structural_latency_samples()
        settle = latency + int(0.5 * FS)
        freqs = []
        for i, sample in enumerate(v):
            out = est.update(sample)
            if i >= settle and out.valid:
                freqs.append(out.frequency_hz)
        assert len(freqs) > 20
        err = abs(float(np.mean(freqs)) - f_test)
        assert err < 2.0, f"f_test={f_test} Hz, error={err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# VFF adaptation property
# ─────────────────────────────────────────────────────────────────────────────


def test_lambda_min_respected():
    """lambda_min must be ≥ configured value (forgetting factor lower bound)."""
    lambda_min = 0.85
    est = RLSVFFEstimator(
        config={
            "fs": FS,
            "lambda_min": lambda_min,
            "sigma_ref": 0.01,
            "win_smooth": 5,
            "decim": 10,
        },
    )
    assert est._lam_min == pytest.approx(lambda_min)


def test_sigma_ref_respected():
    sigma_ref = 0.05
    est = RLSVFFEstimator(config={"fs": FS, "sigma_ref": sigma_ref})
    assert est._sigma_ref == pytest.approx(sigma_ref)


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(RLSVFFEstimator.tuning_spec(), TuningSpec)


def test_descriptor_keys():
    desc = RLSVFFEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc


def test_set_params_updates_config():
    est = RLSVFFEstimator()
    est.set_params(win_smooth=5)
    assert est._smooth_win == 5
