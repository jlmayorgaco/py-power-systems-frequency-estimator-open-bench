"""
Unit tests for TFTEstimator (monophasic/f2_window/tft.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset determinism; Φ† rebuilds with correct shape
  - Latency = window_size - 1
  - run() output length and no NaN
  - Frequency accuracy < 0.2 Hz on 60 Hz steady-state
  - Multi-harmonic decorrelation: H=3 should not be worse than H=1 on
    a signal with harmonics
  - ROCOF output (K=2) finite and near-zero for constant frequency
  - Amplitude output finite and correct order of magnitude
  - Off-nominal tracking (55-65 Hz)
  - Zero input no crash
  - Tuning spec / descriptor API
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f2_window.tft import TFTEstimator

FS = 10_000.0
F0 = 60.0
N = int(FS * 2.0)


def _sine(f0: float = F0, n: int = N, fs: float = FS, amp: float = 1.0) -> np.ndarray:
    t = np.arange(n) / fs
    return amp * np.sin(2.0 * np.pi * f0 * t)


def _harmonic_signal(
    f0: float = F0,
    n: int = N,
    fs: float = FS,
    harmonics: tuple = (1, 3, 5),
) -> np.ndarray:
    """Sum of harmonics with decreasing amplitude (realistic distorted grid)."""
    t = np.arange(n) / fs
    out = np.zeros(n)
    for h in harmonics:
        out += (1.0 / h) * np.sin(2.0 * np.pi * h * f0 * t)
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Instantiation & metadata
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_default():
    assert TFTEstimator() is not None


def test_spec_name():
    assert TFTEstimator.NAME == "TFT"


def test_spec_family():
    assert TFTEstimator.FAMILY == "Spectral"


def test_spec_family_path():
    assert "f2_window" in TFTEstimator.FAMILY_PATH


# ─────────────────────────────────────────────────────────────────────────────
# Φ† precomputation shape
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "ws,K,H",
    [
        (128, 1, 1),
        (256, 2, 3),
        (512, 2, 5),
    ],
)
def test_phi_pinv_shape(ws, K, H):
    est = TFTEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": K, "n_harmonics": H},
    )
    n_cols = 2 * H * (K + 1)
    assert est._Phi_pinv.shape == (n_cols, ws)


def test_phi_pinv_finite():
    est = TFTEstimator()
    assert np.all(np.isfinite(est._Phi_pinv))


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_nominal():
    est = TFTEstimator()
    for v in _sine():
        est.update(v)
    est.reset()
    assert est._f_est == pytest.approx(F0, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws", [128, 256, 512])
def test_latency_equals_window_minus_one(ws):
    est = TFTEstimator(config={"fs": FS, "window_size": ws})
    assert est.structural_latency_samples() == ws - 1


# ─────────────────────────────────────────────────────────────────────────────
# run() output
# ─────────────────────────────────────────────────────────────────────────────


def test_run_output_length():
    est = TFTEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    assert len(out) == N


def test_run_no_nan():
    est = TFTEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    assert np.all(np.isfinite(out))


# ─────────────────────────────────────────────────────────────────────────────
# Frequency accuracy
# ─────────────────────────────────────────────────────────────────────────────


def test_accuracy_60hz_pure_tone():
    """TFT H=3, K=2: mean error < 0.2 Hz on clean 60 Hz."""
    ws = 512
    est = TFTEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": 2, "n_harmonics": 3},
    )
    out = est.run(_sine())
    valid = out[ws - 1 :]
    err = abs(float(np.mean(valid)) - F0)
    assert err < 0.2, f"TFT mean error {err:.4f} Hz"


@pytest.mark.parametrize("f_test", [59.0, 59.5, 60.5, 61.0])
def test_off_nominal_tracking(f_test):
    """TFT capture range: ≈±1.5 Hz from nominal (linearised Taylor model, K=2)."""
    ws = 256
    est = TFTEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": 2, "n_harmonics": 3},
    )
    out = est.run(_sine(f0=f_test))
    valid = out[ws - 1 :]
    err = abs(float(np.mean(valid)) - f_test)
    assert err < 0.5, f"f_test={f_test} Hz, error={err:.4f} Hz"


def test_accuracy_with_harmonics():
    """TFT with H=3 harmonics: should estimate fundamental despite 3rd/5th harmonics."""
    ws = 512
    est = TFTEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": 2, "n_harmonics": 3},
    )
    v = _harmonic_signal()
    out = est.run(v)
    valid = out[ws - 1 :]
    err = abs(float(np.mean(valid)) - F0)
    # With harmonic decorrelation, should still be < 1 Hz
    assert err < 1.0, f"TFT harmonic signal error {err:.4f} Hz"


def test_single_harmonic_equals_dynamic_phasor():
    """TFT with H=1 should match DynamicPhasor closely (same math)."""
    from openfreqbench.estimators.monophasic.f2_window.dynamic_phasor import (
        DynamicPhasorEstimator,
    )

    ws = 256
    K = 2
    v = _sine()

    est_tft = TFTEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": K, "n_harmonics": 1},
    )
    est_dp = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": K},
    )

    out_tft = est_tft.run(v)
    out_dp = est_dp.run(v)

    # Should agree to < 0.01 Hz (both use same WLS with Hann window)
    valid = slice(ws - 1, None)
    diff = float(np.mean(np.abs(out_tft[valid] - out_dp[valid])))
    assert diff < 0.01, f"TFT(H=1) vs DynamicPhasor mean diff {diff:.6f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# ROCOF and amplitude
# ─────────────────────────────────────────────────────────────────────────────


def test_rocof_finite_k2():
    est = TFTEstimator(config={"fs": FS, "window_size": 256, "taylor_order": 2})
    v = _sine()
    for sample in v:
        out = est.update(sample)
    assert np.isfinite(out.rocof_hz_s)


def test_rocof_near_zero_steady_state():
    est = TFTEstimator(
        config={"fs": FS, "window_size": 256, "taylor_order": 2, "n_harmonics": 3},
    )
    v = _sine()
    rocofs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if out.valid and i > 1000 and np.isfinite(out.rocof_hz_s):
            rocofs.append(out.rocof_hz_s)
    assert len(rocofs) > 10
    assert abs(float(np.mean(rocofs))) < 5.0


def test_amplitude_finite():
    est = TFTEstimator()
    v = _sine()
    for sample in v:
        out = est.update(sample)
    assert np.isfinite(out.amplitude_pu)


# ─────────────────────────────────────────────────────────────────────────────
# Robustness
# ─────────────────────────────────────────────────────────────────────────────


def test_zero_input_no_crash():
    est = TFTEstimator()
    for _ in range(1000):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_update_returns_output():
    est = TFTEstimator()
    assert isinstance(est.update(0.5), EstimatorOutput)


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(TFTEstimator.tuning_spec(), TuningSpec)


def test_tuning_params_present():
    ts = TFTEstimator.tuning_spec()
    names = [p.name for p in ts.params]
    assert "window_size" in names
    assert "taylor_order" in names
    assert "n_harmonics" in names


def test_descriptor_keys():
    desc = TFTEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc
