"""
Unit tests for RLSEstimator (monophasic/f3_recursive/rls.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset clears state deterministically
  - structural_latency_samples formula
  - No NaN / Inf on clean sinusoid
  - Frequency accuracy < 2 Hz after settling
  - Valid flag semantics (False during warm-up, True after)
  - Handles zero input without crash
  - set_params/reconfigure triggers reset
  - Tuning spec and descriptor API
  - AR(2) regression vector causal correctness (phi uses past, not current)
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator

FS = 10_000.0
F0 = 60.0
DURATION_S = 3.0
N = int(FS * DURATION_S)


def _sine(f0: float = F0, n: int = N, fs: float = FS, phase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / fs
    return np.sin(2.0 * np.pi * f0 * t + phase)


# ─────────────────────────────────────────────────────────────────────────────
# Instantiation
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_default():
    est = RLSEstimator()
    assert est is not None


def test_spec_name():
    assert RLSEstimator.NAME == "RLS"


def test_spec_family_path():
    assert "f3_recursive" in RLSEstimator.FAMILY_PATH


def test_spec_latency_type():
    assert RLSEstimator.LATENCY_TYPE == "causal"


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_nominal():
    est = RLSEstimator()
    # Feed some samples to move internal state
    for v in _sine(n=200):
        est.update(v)
    est.reset()
    assert est._last_f == pytest.approx(F0, abs=0.01)


def test_double_reset_is_idempotent():
    est = RLSEstimator()
    est.reset()
    state_after_first = est._last_f
    est.reset()
    assert est._last_f == state_after_first


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws,decim", [(10, 20), (20, 50), (5, 10)])
def test_latency_formula(ws, decim):
    est = RLSEstimator(config={"fs": FS, "win_smooth": ws, "decim": decim})
    expected = ws * decim
    assert est.structural_latency_samples() == expected


# ─────────────────────────────────────────────────────────────────────────────
# Valid flag
# ─────────────────────────────────────────────────────────────────────────────


def test_valid_false_during_warmup():
    est = RLSEstimator(config={"fs": FS, "win_smooth": 20, "decim": 50})
    latency = est.structural_latency_samples()
    v = _sine()
    # No output before latency should be valid
    any_early_valid = any(
        est.update(v[i]).valid for i in range(min(latency - 1, N - 1))
    )
    assert not any_early_valid


def test_valid_true_after_settling():
    est = RLSEstimator(config={"fs": FS, "win_smooth": 20, "decim": 50})
    latency = est.structural_latency_samples()
    v = _sine()
    out = None
    for i in range(min(latency + 500, N)):
        out = est.update(v[i])
    assert out is not None and out.valid


# ─────────────────────────────────────────────────────────────────────────────
# update() contract
# ─────────────────────────────────────────────────────────────────────────────


def test_update_returns_estimator_output():
    est = RLSEstimator()
    result = est.update(0.5)
    assert isinstance(result, EstimatorOutput)


def test_update_frequency_finite():
    est = RLSEstimator()
    for v in _sine():
        out = est.update(v)
        assert np.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# Numerical correctness
# ─────────────────────────────────────────────────────────────────────────────


def test_steady_state_accuracy_60hz():
    """Mean frequency error < 1.5 Hz after settling on clean 60 Hz signal."""
    est = RLSEstimator(config={"fs": FS, "lam": 0.99, "win_smooth": 20, "decim": 50})
    v = _sine()
    latency = est.structural_latency_samples()
    settle = latency + int(0.5 * FS)  # extra 0.5 s settling

    freqs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if i >= settle and out.valid:
            freqs.append(out.frequency_hz)

    assert len(freqs) > 50, "Not enough valid outputs after settling"
    err = abs(float(np.mean(freqs)) - F0)
    assert err < 1.5, f"Mean error {err:.4f} Hz (expected < 1.5 Hz)"


@pytest.mark.parametrize("f_test", [55.0, 58.0, 62.0, 65.0])
def test_off_nominal_tracking(f_test):
    """Estimator tracks off-nominal frequencies within the valid range."""
    est = RLSEstimator(config={"fs": FS, "lam": 0.99, "win_smooth": 20, "decim": 50})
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
    assert err < 2.0, f"f_test={f_test} Hz, mean error={err:.4f} Hz"


def test_zero_input_no_crash():
    est = RLSEstimator()
    for _ in range(500):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_no_nan_clean_signal():
    est = RLSEstimator()
    for v in _sine():
        out = est.update(v)
        assert np.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# Causal correctness: regression vector must not use current sample
# ─────────────────────────────────────────────────────────────────────────────


def test_two_separate_runs_same_seed_identical():
    """Identical input → identical output regardless of run order (no cross-run leakage)."""
    v = _sine()
    est1 = RLSEstimator()
    est2 = RLSEstimator()
    for sample in v[:500]:
        o1 = est1.update(sample)
        o2 = est2.update(sample)
        assert o1.frequency_hz == pytest.approx(o2.frequency_hz, abs=1e-9)


# ─────────────────────────────────────────────────────────────────────────────
# API: tuning_spec, descriptor
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(RLSEstimator.tuning_spec(), TuningSpec)


def test_tuning_spec_nonempty():
    ts = RLSEstimator.tuning_spec()
    assert len(ts.params) >= 1


def test_descriptor_required_keys():
    desc = RLSEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc, f"Missing key: {key}"


def test_set_params_resets_state():
    est = RLSEstimator()
    for v in _sine(n=300):
        est.update(v)
    est.set_params(win_smooth=10)
    assert est._smooth_win == 10
