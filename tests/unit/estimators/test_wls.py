"""
Unit tests for WindowedLeastSquaresEstimator
(monophasic/f3_recursive/windowed_ls.py)

Coverage:
  - Instantiation and SPEC metadata
  - Reset clears state
  - Latency = window_size
  - Valid flag: False before buffer full, True after
  - No NaN/Inf on clean signal
  - Frequency accuracy < 0.5 Hz on 60 Hz pure tone (periodogram should be tight)
  - run() output length matches input
  - Off-nominal tracking (55-65 Hz)
  - Zero / constant input handled gracefully
  - Tuning spec / descriptor API
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.common.types import EstimatorOutput, TuningSpec
from openfreqbench.estimators.monophasic.f3_recursive.windowed_ls import (
    WindowedLeastSquaresEstimator,
)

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
    assert WindowedLeastSquaresEstimator() is not None


def test_spec_name():
    assert WindowedLeastSquaresEstimator.NAME == "WLS"


def test_spec_family_and_cost_metadata():
    cls = WindowedLeastSquaresEstimator
    assert cls.SPEC.family == "Spectral"
    assert cls.SPEC.complexity == "O(N)"


def test_spec_family_path():
    # The path mirrors the file location and is independent of the family label.
    module = WindowedLeastSquaresEstimator.__module__
    assert WindowedLeastSquaresEstimator.FAMILY_PATH == "monophasic/f3_recursive"
    assert ".monophasic.f3_recursive." in module


@pytest.mark.parametrize("policy", ["periodogram-v1", "real-ls-v1"])
@pytest.mark.parametrize("window_size", [128, 512, 4096])
def test_search_evaluations_do_not_grow_with_window(policy, window_size):
    """The O(N) label holds because one search has a fixed evaluation count.

    With the current settings the count is 86: 64 grid points, 2 golden-section
    openers and 20 iterations. The bounds leave room to retune the tolerance.
    """
    est = WindowedLeastSquaresEstimator(
        {"window_size": window_size, "criterion_policy": policy},
    )
    criterion = est._criterion
    lengths = []

    def counted(y, f):
        lengths.append(len(y))
        return criterion(y, f)

    est._criterion = counted
    est._periodogram_search(_sine(f0=60.0, n=window_size))
    assert 80 <= len(lengths) <= 86
    assert set(lengths) == {window_size}


# ─────────────────────────────────────────────────────────────────────────────
# Reset
# ─────────────────────────────────────────────────────────────────────────────


def test_reset_clears_buffer():
    est = WindowedLeastSquaresEstimator()
    for v in _sine(n=200):
        est.update(v)
    est.reset()
    assert len(est._buf) == 0


def test_reset_restores_nominal():
    est = WindowedLeastSquaresEstimator()
    for v in _sine(n=200):
        est.update(v)
    est.reset()
    assert est._f_est == pytest.approx(F0, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# Latency
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ws", [128, 256, 512])
def test_latency_equals_window_size(ws):
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": ws})
    assert est.structural_latency_samples() == ws


# ─────────────────────────────────────────────────────────────────────────────
# Valid flag
# ─────────────────────────────────────────────────────────────────────────────


def test_valid_false_before_buffer_full():
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": 256})
    v = _sine()
    for i in range(255):
        out = est.update(v[i])
        assert not out.valid, f"Should be invalid at sample {i}"


def test_valid_true_after_buffer_full():
    est = WindowedLeastSquaresEstimator(
        config={"fs": FS, "window_size": 64, "hop_size": 32},
    )
    v = _sine()
    out = None
    for i in range(200):
        out = est.update(v[i])
    assert out is not None and out.valid


# ─────────────────────────────────────────────────────────────────────────────
# update() / run() contract
# ─────────────────────────────────────────────────────────────────────────────


def test_update_returns_output():
    est = WindowedLeastSquaresEstimator()
    assert isinstance(est.update(0.5), EstimatorOutput)


def test_run_output_length():
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": 128})
    out = est.run(_sine())
    assert len(out) == N


def test_run_no_nan():
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": 128})
    out = est.run(_sine())
    assert np.all(np.isfinite(out))


# ─────────────────────────────────────────────────────────────────────────────
# Frequency accuracy (periodogram has sub-bin resolution)
# ─────────────────────────────────────────────────────────────────────────────


def test_accuracy_60hz_run():
    """WLS batch mode: mean frequency error < 0.5 Hz after first window."""
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine())
    ws = 256
    valid = out[ws:]  # skip first incomplete window
    valid = valid[np.isfinite(valid)]
    err = abs(float(np.mean(valid)) - F0)
    assert err < 0.5, f"WLS run() mean error {err:.4f} Hz"


def test_accuracy_60hz_update():
    """WLS update() mode: mean frequency error < 1 Hz after settling."""
    est = WindowedLeastSquaresEstimator(
        config={"fs": FS, "window_size": 256, "hop_size": 128},
    )
    v = _sine()
    freqs = []
    for i, sample in enumerate(v):
        out = est.update(sample)
        if out.valid and i > 512:
            freqs.append(out.frequency_hz)

    assert len(freqs) > 10
    err = abs(float(np.mean(freqs)) - F0)
    assert err < 1.0, f"WLS update() mean error {err:.4f} Hz"


@pytest.mark.parametrize("f_test", [55.0, 58.0, 62.0, 65.0])
def test_off_nominal_run(f_test):
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": 256})
    out = est.run(_sine(f0=f_test))
    valid = out[256:]
    valid = valid[np.isfinite(valid)]
    err = abs(float(np.mean(valid)) - f_test)
    assert err < 1.0, f"f_test={f_test} Hz, error={err:.4f} Hz"


# ─────────────────────────────────────────────────────────────────────────────
# Robustness
# ─────────────────────────────────────────────────────────────────────────────


def test_zero_input_no_crash():
    est = WindowedLeastSquaresEstimator()
    for _ in range(1000):
        out = est.update(0.0)
    assert np.isfinite(out.frequency_hz)


def test_constant_input_no_crash():
    est = WindowedLeastSquaresEstimator()
    for _ in range(1000):
        out = est.update(1.0)
    assert np.isfinite(out.frequency_hz)


# ─────────────────────────────────────────────────────────────────────────────
# Periodogram internal
# ─────────────────────────────────────────────────────────────────────────────


def test_periodogram_search_finds_60hz():
    """_periodogram_search finds the fundamental within 1 Hz on a pure 60 Hz tone.

    The coarse-grid + golden-section search trades per-block precision for
    speed.  Full waveform accuracy (via run()) is tighter because ZOH averaging
    suppresses coarse-grid quantisation error.
    """
    est = WindowedLeastSquaresEstimator(config={"fs": FS, "window_size": 512})
    y = _sine(n=512)
    f_hat = est._periodogram_search(y)
    assert abs(f_hat - F0) < 1.0, f"Search found {f_hat:.4f} Hz, expected ~60 Hz"


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────


def test_tuning_spec_type():
    assert isinstance(WindowedLeastSquaresEstimator.tuning_spec(), TuningSpec)


def test_descriptor_keys():
    desc = WindowedLeastSquaresEstimator.descriptor()
    for key in ("name", "family", "family_path", "complexity", "latency_type"):
        assert key in desc
