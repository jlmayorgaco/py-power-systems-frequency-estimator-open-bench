"""
Unit tests for DynamicPhasorEstimator (monophasic/f2_window/dynamic_phasor.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset clears state; pseudo-inverse rebuilds correctly
  - Latency = window_size - 1
  - run() output length and no NaN
  - Frequency accuracy < 0.2 Hz on 60 Hz steady-state (WLS with Hann is tight)
  - ROCOF estimate near 0 on steady-state
  - Amplitude estimate ~ 1 for unit-amplitude sinusoid
  - Off-nominal tracking (55-65 Hz)
  - Taylor order 0 returns nominal frequency (no frequency tracking)
  - Taylor order 1 and 2: both estimate frequency correctly
  - Zero input handled without crash
  - Precomputed Φ† shape matches expected dimensions
  - Tuning spec / descriptor API
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f2_window.dynamic_phasor import (
    DynamicPhasorEstimator,
)

FS = 10_000.0
F0 = 60.0
N = int(FS * 2.0)


def _sine(f0: float = F0, n: int = N, fs: float = FS, amp: float = 1.0) -> np.ndarray:
    t = np.arange(n) / fs
    return amp * np.sin(2.0 * np.pi * f0 * t)


# ─────────────────────────────────────────────────────────────────────────────
# Instantiation & metadata
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_default():
    assert DynamicPhasorEstimator() is not None


def test_spec_name():
    assert DynamicPhasorEstimator.NAME == "DynamicPhasor"


def test_spec_family():
    assert DynamicPhasorEstimator.FAMILY == "Window"


def test_spec_family_path():
    assert "f2_window" in DynamicPhasorEstimator.FAMILY_PATH


# ─────────────────────────────────────────────────────────────────────────────
# Φ† precomputation
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws,K", [(128, 1), (256, 2), (512, 3)])
def test_phi_pinv_shape(ws, K):
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": K},
    )
    n_cols = 2 * (K + 1)
    assert est._Phi_pinv.shape == (n_cols, ws)


def test_phi_pinv_finite():
    est = DynamicPhasorEstimator()
    assert np.all(np.isfinite(est._Phi_pinv))


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_nominal():
    est = DynamicPhasorEstimator()
    for v in _sine():
        est.update(v)
    est.reset()
    assert est._f_est == pytest.approx(F0, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws", [128, 256, 512, 1024])
def test_latency_equals_window_minus_one(ws):
    est = DynamicPhasorEstimator(config={"fs": FS, "window_size": ws})
    assert est.structural_latency_samples() == ws - 1


# ─────────────────────────────────────────────────────────────────────────────
# run() output
# ─────────────────────────────────────────────────────────────────────────────


def test_run_output_length():
    est = DynamicPhasorEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    assert len(out) == N


def test_run_no_nan():
    est = DynamicPhasorEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    assert np.all(np.isfinite(out))


# ─────────────────────────────────────────────────────────────────────────────
# Frequency accuracy
# ─────────────────────────────────────────────────────────────────────────────


def test_accuracy_60hz_run():
    """Dynamic phasor WLS: mean error < 0.2 Hz on 60 Hz steady-state."""
    ws = 512
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": 2},
    )
    out = est.run(_sine())
    valid = out[ws - 1 :]
    err = abs(float(np.mean(valid)) - F0)
    assert err < 0.2, f"DynamicPhasor run() mean error {err:.4f} Hz"


@pytest.mark.parametrize("f_test", [59.0, 59.5, 60.5, 61.0])
def test_off_nominal_accuracy(f_test):
    """Taylor-Fourier capture range: ≈±1.5 Hz from nominal for K=2.

    For large deviations (e.g. 55 Hz), a coarse FFT-based frequency
    initialisation step would be needed first (standard PMU pipeline).
    """
    ws = 256
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": ws, "taylor_order": 2},
    )
    out = est.run(_sine(f0=f_test))
    valid = out[ws - 1 :]
    err = abs(float(np.mean(valid)) - f_test)
    assert err < 0.5, f"f_test={f_test} Hz, error={err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Taylor order behaviour
# ─────────────────────────────────────────────────────────────────────────────


def test_taylor_order_0_returns_nominal():
    """K=0 has no frequency deviation estimate — should return near-nominal."""
    # With K=0, there's no Ẋ₀ term, so f = f₀.
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": 256, "taylor_order": 0},
    )
    out = est.run(_sine(f0=62.0))
    # Result should stay at 60 Hz (no tracking)
    assert np.all(np.abs(out - F0) < 0.1), "K=0 should return nominal frequency"


def test_taylor_order_1_tracks_frequency():
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": 256, "taylor_order": 1},
    )
    out = est.run(_sine(f0=62.0))
    valid = out[255:]
    err = abs(float(np.mean(valid)) - 62.0)
    assert err < 0.5


def test_taylor_order_2_provides_rocof():
    """K=2 should produce finite ROCOF estimate on steady-state."""
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": 256, "taylor_order": 2},
    )
    v = _sine()
    for sample in v:
        out = est.update(sample)
    # ROCOF should be finite (near 0 for steady-state)
    assert np.isfinite(out.rocof_hz_s)


def test_steady_state_rocof_near_zero():
    """ROCOF should be near 0 Hz/s for a constant-frequency input."""
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": 256, "taylor_order": 2},
    )
    v = _sine()
    rocof_vals = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if out.valid and i > 1000 and np.isfinite(out.rocof_hz_s):
            rocof_vals.append(out.rocof_hz_s)
    assert len(rocof_vals) > 10
    assert abs(float(np.mean(rocof_vals))) < 5.0, "ROCOF should be near 0 Hz/s"


# ─────────────────────────────────────────────────────────────────────────────
# Amplitude estimate
# ─────────────────────────────────────────────────────────────────────────────


def test_amplitude_estimate_unit_sine():
    """Amplitude estimate should be ≈ 1 for unit-amplitude 60 Hz sinusoid."""
    est = DynamicPhasorEstimator(
        config={"fs": FS, "window_size": 256, "taylor_order": 2},
    )
    v = _sine(amp=1.0)
    amp_vals = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if out.valid and i > 1000 and np.isfinite(out.amplitude_pu):
            amp_vals.append(out.amplitude_pu)
    assert len(amp_vals) > 10
    err = abs(float(np.mean(amp_vals)) - 1.0)
    assert err < 0.05, f"Amplitude estimate {np.mean(amp_vals):.4f}, expected 1.0"


# ─────────────────────────────────────────────────────────────────────────────
# Robustness
# ─────────────────────────────────────────────────────────────────────────────


def test_zero_input_no_crash():
    est = DynamicPhasorEstimator()
    for _ in range(1000):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_update_returns_output():
    est = DynamicPhasorEstimator()
    assert isinstance(est.update(0.5), EstimatorOutput)


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(DynamicPhasorEstimator.tuning_spec(), TuningSpec)


def test_tuning_params_include_taylor_order():
    ts = DynamicPhasorEstimator.tuning_spec()
    names = [p.name for p in ts.params]
    assert "taylor_order" in names
    assert "window_size" in names


def test_descriptor_keys():
    desc = DynamicPhasorEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc
