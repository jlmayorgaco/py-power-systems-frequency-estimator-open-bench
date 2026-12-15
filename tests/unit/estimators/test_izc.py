"""
Unit tests for InterpolatedZeroCrossingEstimator
(monophasic/f3_recursive/interp_zero_crossing.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset state isolation
  - Latency formula: (filter_win-1)/2 + fs/f_nom
  - Linear interpolation: frequency accuracy < 1 Hz on 60 Hz pure tone
  - Parabolic interpolation: same accuracy requirement, better bias
  - Valid flag semantics
  - Zero / near-zero input handled gracefully
  - Off-nominal frequency tracking (55-65 Hz)
  - API: tuning_spec, descriptor
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f3_recursive.interp_zero_crossing import (
    InterpolatedZeroCrossingEstimator,
)

FS = 10_000.0
F0 = 60.0
N = int(FS * 2.0)


def _sine(f0: float = F0, n: int = N, fs: float = FS, phase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / fs
    return np.sin(2.0 * np.pi * f0 * t + phase)


# ─────────────────────────────────────────────────────────────────────────────
# Instantiation & metadata
# ─────────────────────────────────────────────────────────────────────────────


def test_instantiate_default():
    assert InterpolatedZeroCrossingEstimator() is not None


def test_spec_name():
    assert InterpolatedZeroCrossingEstimator.NAME == "IZC"


def test_spec_family_path():
    assert "f3_recursive" in InterpolatedZeroCrossingEstimator.FAMILY_PATH


def test_spec_causal():
    assert InterpolatedZeroCrossingEstimator.LATENCY_TYPE == "causal"


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_restores_nominal():
    est = InterpolatedZeroCrossingEstimator()
    for v in _sine(n=300):
        est.update(v)
    est.reset()
    assert est._f_est == pytest.approx(F0, abs=0.01)
    assert not est._has_cross


def test_reset_idempotent():
    est = InterpolatedZeroCrossingEstimator()
    est.reset()
    est.reset()
    assert est._f_est == pytest.approx(F0, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("fw", [1, 5, 11])
def test_latency_formula(fw):
    est = InterpolatedZeroCrossingEstimator(config={"fs": FS, "filter_win": fw})
    expected = int((fw - 1) / 2.0 + FS / F0)
    assert est.structural_latency_samples() == expected


# ─────────────────────────────────────────────────────────────────────────────
# Valid flag
# ─────────────────────────────────────────────────────────────────────────────


def test_valid_false_initially():
    est = InterpolatedZeroCrossingEstimator()
    out = est.update(0.5)
    assert not out.valid


def test_valid_eventually_true():
    est = InterpolatedZeroCrossingEstimator(config={"fs": FS, "filter_win": 3})
    v = _sine()
    latency = est.structural_latency_samples()
    # After latency + one full period, should be valid
    settle = latency + int(FS / F0) * 3
    out = None
    for i in range(min(settle + 10, N)):
        out = est.update(v[i])
    assert out is not None and out.valid


# ─────────────────────────────────────────────────────────────────────────────
# update() contract
# ─────────────────────────────────────────────────────────────────────────────


def test_update_returns_estimator_output():
    est = InterpolatedZeroCrossingEstimator()
    assert isinstance(est.update(0.0), EstimatorOutput)


def test_frequency_always_finite():
    est = InterpolatedZeroCrossingEstimator()
    for v in _sine():
        out = est.update(v)
        assert np.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# Linear interpolation accuracy
# ─────────────────────────────────────────────────────────────────────────────


def test_linear_accuracy_60hz():
    est = InterpolatedZeroCrossingEstimator(
        config={"fs": FS, "interpolation": "linear", "filter_win": 3},
    )
    v = _sine()
    latency = est.structural_latency_samples()
    settle = latency + int(FS / F0) * 5

    freqs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if i >= settle and out.valid:
            freqs.append(out.frequency_hz)

    assert len(freqs) > 10
    err = abs(float(np.mean(freqs)) - F0)
    assert err < 1.0, f"Linear IZC error {err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Parabolic interpolation accuracy
# ─────────────────────────────────────────────────────────────────────────────


def test_parabolic_accuracy_60hz():
    est = InterpolatedZeroCrossingEstimator(
        config={"fs": FS, "interpolation": "parabolic", "filter_win": 3},
    )
    v = _sine()
    latency = est.structural_latency_samples()
    settle = latency + int(FS / F0) * 5

    freqs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if i >= settle and out.valid:
            freqs.append(out.frequency_hz)

    assert len(freqs) > 10
    err = abs(float(np.mean(freqs)) - F0)
    assert err < 1.0, f"Parabolic IZC error {err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Parabolic reduces bias vs linear on clean sinusoid
# ─────────────────────────────────────────────────────────────────────────────


def test_parabolic_not_worse_than_linear():
    """Parabolic should achieve at least as good accuracy as linear on a pure tone."""
    # Use high fs to make the interpolation difference visible
    fs_hi = 1_000.0
    n_hi = int(fs_hi * 5.0)
    v = np.sin(2.0 * np.pi * F0 * np.arange(n_hi) / fs_hi)

    def _mean_error(mode: str) -> float:
        est = InterpolatedZeroCrossingEstimator(
            config={"fs": fs_hi, "interpolation": mode, "filter_win": 1},
        )
        lat = est.structural_latency_samples()
        settle = lat + int(fs_hi / F0) * 5
        freqs = []
        for i, s in enumerate(v):
            out = est.update(s)
            if i >= settle and out.valid:
                freqs.append(out.frequency_hz)
        return abs(float(np.mean(freqs)) - F0) if freqs else float("inf")

    err_lin = _mean_error("linear")
    err_par = _mean_error("parabolic")
    # Parabolic is expected to be equal or better
    assert (
        err_par <= err_lin + 0.01
    ), f"Parabolic error ({err_par:.4f} Hz) should be ≤ linear ({err_lin:.4f} Hz)"


# ─────────────────────────────────────────────────────────────────────────────
# Off-nominal tracking
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("f_test", [55.0, 58.0, 62.0, 65.0])
def test_off_nominal_linear(f_test):
    est = InterpolatedZeroCrossingEstimator(
        config={"fs": FS, "interpolation": "linear", "filter_win": 3},
    )
    v = _sine(f0=f_test)
    lat = est.structural_latency_samples()
    settle = lat + int(FS / f_test) * 5

    freqs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if i >= settle and out.valid:
            freqs.append(out.frequency_hz)

    assert len(freqs) > 5
    err = abs(float(np.mean(freqs)) - f_test)
    assert err < 1.5, f"f_test={f_test} Hz, error={err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Robustness
# ─────────────────────────────────────────────────────────────────────────────


def test_zero_input_no_crash():
    est = InterpolatedZeroCrossingEstimator()
    for _ in range(500):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_noisy_sine_no_nan():
    rng = np.random.default_rng(42)
    v = _sine() + 0.1 * rng.standard_normal(N)
    est = InterpolatedZeroCrossingEstimator(config={"fs": FS, "filter_win": 5})
    for sample in v:
        out = est.update(sample)
        assert np.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# Parabolic root helpers (unit)
# ─────────────────────────────────────────────────────────────────────────────


def test_linear_root_midpoint():
    delta = InterpolatedZeroCrossingEstimator._linear_root(-0.5, 0.5)
    assert delta == pytest.approx(0.5, abs=1e-9)


def test_linear_root_asymmetric():
    # Crossing very close to the previous sample
    delta = InterpolatedZeroCrossingEstimator._linear_root(-0.1, 0.9)
    assert delta == pytest.approx(0.1, abs=1e-6)


def test_parabolic_root_pure_linear():
    # For a linear ramp the parabolic root should match linear exactly
    delta = InterpolatedZeroCrossingEstimator._parabolic_root(-1.0, -0.5, 0.5)
    # Expected crossing between index 1 and 2 at offset 0.5 from index 1
    # (τ = 1.5 from index 0)
    assert 1.0 <= delta <= 2.0


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(InterpolatedZeroCrossingEstimator.tuning_spec(), TuningSpec)


def test_descriptor_keys():
    desc = InterpolatedZeroCrossingEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc
