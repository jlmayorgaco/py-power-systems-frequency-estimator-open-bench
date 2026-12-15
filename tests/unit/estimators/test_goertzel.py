"""
Unit tests for GoertzelEstimator (monophasic/f2_window/goertzel.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset clears state
  - Latency = window_size - 1
  - No NaN on clean signal (update and run)
  - Frequency accuracy < 0.5 Hz on 60 Hz pure tone (Jacobsen has tight sub-bin resolution)
  - run() output length matches input
  - Block-mode: estimate per block, ZOH between blocks
  - Off-nominal tracking (55-65 Hz)
  - Goertzel complex output: correct DFT value at nominal bin
  - Jacobsen interpolation: δ=0 for exact-bin sinusoid
  - Zero input no crash
  - Tuning spec / descriptor API
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f2_window.goertzel import GoertzelEstimator

FS = 10_000.0
F0 = 60.0
N = int(FS * 2.0)


def _sine(f0: float = F0, n: int = N, fs: float = FS) -> np.ndarray:
    t = np.arange(n) / fs
    return np.sin(2.0 * np.pi * f0 * t)


# ─────────────────────────────────────────────────────────────────────────────
# Instantiation & metadata
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_default():
    assert GoertzelEstimator() is not None


def test_spec_name():
    assert GoertzelEstimator.NAME == "Goertzel"


def test_spec_family_path():
    assert "f2_window" in GoertzelEstimator.FAMILY_PATH


def test_spec_family():
    assert GoertzelEstimator.FAMILY == "Window"


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_nominal():
    est = GoertzelEstimator()
    for v in _sine(n=1024):
        est.update(v)
    est.reset()
    assert est._f_est == pytest.approx(F0, abs=0.01)


def test_reset_clears_buffer():
    est = GoertzelEstimator(config={"fs": FS, "window_size": 256})
    for v in _sine(n=300):
        est.update(v)
    est.reset()
    assert len(est._buf) == 0


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws", [256, 512, 1024])
def test_latency_equals_window_size_minus_one(ws):
    est = GoertzelEstimator(config={"fs": FS, "window_size": ws})
    assert est.structural_latency_samples() == ws - 1


# ─────────────────────────────────────────────────────────────────────────────
# run() output
# ─────────────────────────────────────────────────────────────────────────────


def test_run_output_length():
    est = GoertzelEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    assert len(out) == N


def test_run_no_nan():
    est = GoertzelEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    assert np.all(np.isfinite(out))


# ─────────────────────────────────────────────────────────────────────────────
# Frequency accuracy
# ─────────────────────────────────────────────────────────────────────────────


def test_accuracy_60hz_run():
    """Goertzel + Jacobsen: mean error < 0.5 Hz on 60 Hz tone."""
    ws = 512
    est = GoertzelEstimator(config={"fs": FS, "window_size": ws})
    out = est.run(_sine())
    valid = out[ws - 1 :]
    valid = valid[np.isfinite(valid)]
    err = abs(float(np.mean(valid)) - F0)
    assert err < 0.5, f"Goertzel run() mean error {err:.4f} Hz"


@pytest.mark.parametrize("f_test", [55.0, 57.5, 62.5, 65.0])
def test_off_nominal_run(f_test):
    est = GoertzelEstimator(config={"fs": FS, "window_size": 512})
    out = est.run(_sine(f0=f_test))
    valid = out[511:]
    valid = valid[np.isfinite(valid)]
    err = abs(float(np.mean(valid)) - f_test)
    assert err < 0.5, f"f_test={f_test} Hz, error={err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Goertzel algorithm correctness
# ─────────────────────────────────────────────────────────────────────────────


def test_goertzel_matches_fft():
    """Goertzel complex output must match numpy fft at the same bin."""
    N_block = 512
    k = 31
    coeff = 2.0 * math.cos(2.0 * math.pi * k / N_block)
    x = np.random.default_rng(0).standard_normal(N_block)

    est = GoertzelEstimator(config={"fs": FS, "window_size": N_block})
    Y_goertzel = est._goertzel_complex(x, k, coeff)
    Y_fft = np.fft.fft(x)[k]

    assert abs(Y_goertzel.real - Y_fft.real) < 1e-6
    assert abs(Y_goertzel.imag - Y_fft.imag) < 1e-6


def test_jacobsen_exact_bin():
    """When signal frequency is exactly at bin k, Jacobsen interpolation gives δ≈0."""
    N_block = 512
    # Signal exactly at bin k0 = round(60 * 512 / 10000) = 3
    k0 = round(F0 * N_block / FS)
    f_exact = k0 * FS / N_block  # exact bin frequency
    x = np.sin(2.0 * np.pi * f_exact * np.arange(N_block) / FS)

    est = GoertzelEstimator(config={"fs": FS, "window_size": N_block})
    X = [
        est._goertzel_complex(x, k, 2.0 * math.cos(2.0 * math.pi * k / N_block))
        for k in est._bins
    ]

    f_hat = est._jacobsen_interpolate(X[0], X[1], X[2])
    assert abs(f_hat - f_exact) < 0.01, f"Jacobsen error {abs(f_hat - f_exact):.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Robustness
# ─────────────────────────────────────────────────────────────────────────────


def test_zero_input_no_crash():
    est = GoertzelEstimator()
    for _ in range(1000):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_update_returns_output():
    est = GoertzelEstimator()
    assert isinstance(est.update(0.5), EstimatorOutput)


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(GoertzelEstimator.tuning_spec(), TuningSpec)


def test_tuning_spec_params():
    ts = GoertzelEstimator.tuning_spec()
    names = [p.name for p in ts.params]
    assert "window_size" in names


def test_descriptor_keys():
    desc = GoertzelEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc
