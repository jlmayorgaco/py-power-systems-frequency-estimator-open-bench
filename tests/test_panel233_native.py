"""Boundary and output tests for the optional standalone P03 library."""

import math
import os
from pathlib import Path
import sys

import numpy as np
import pytest
from scripts.native233 import Native233

WINDOW = 333
IPDFT_RES = 10000.0 / WINDOW
IPDFT_CONFIG_N = 4 + 6 * WINDOW
TFT_CONFIG_N = 2 + 4 * WINDOW


def _ipdft_config(delta=0.0):
    cfg = np.zeros(IPDFT_CONFIG_N, dtype=np.float64)
    cfg[:4] = (WINDOW, 2, IPDFT_RES, 60.0)
    # Constant input gives bin magnitudes 1, 0, ratio. This exposes the
    # parabola and range check without relying on a long signal fixture.
    ratio = (2.0 + delta) / (2.0 - delta)
    br = cfg[4 : 4 + 3 * WINDOW].reshape(3, WINDOW)
    br[0, 0] = 1.0
    br[2, 0] = ratio
    return cfg


def _tft_config():
    cfg = np.zeros(TFT_CONFIG_N, dtype=np.float64)
    cfg[:2] = (WINDOW, 2.0 * math.pi * 60.0)
    # Oldest tap makes startup padding observable; p1 is purely imaginary.
    cfg[2] = 1.0
    cfg[2 + 2 * WINDOW + WINDOW] = 1.0
    return cfg


@pytest.fixture(scope="module")
def native():
    override = os.environ.get("OFB_PANEL233_LIBRARY")
    ext = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    path = (
        Path(override)
        if override
        else (
            Path(__file__).resolve().parents[1]
            / "build"
            / "native"
            / ("panel233" + ext)
        )
    )
    if not path.is_file():
        pytest.skip(
            "Build the optional library with python scripts/build_native.py --panel233",
        )
    return Native233(path)


def test_ipdft_prefix_threshold_hold_and_reset(native):
    # Candidate at each inclusive sanity boundary, plus values immediately
    # beyond them that must keep the prior nominal estimate.
    for target, should_accept in (
        (40.0, True),
        (90.0, True),
        (39.9, False),
        (90.1, False),
    ):
        delta = target / IPDFT_RES - 2.0
        config = _ipdft_config(delta)
        signal = np.ones(345, dtype=np.float64)
        full = native(1, signal, config)
        expected = target if should_accept else 60.0
        assert full[WINDOW - 2] == 60.0
        assert full[WINDOW - 1] == pytest.approx(expected, abs=1e-11)
        np.testing.assert_array_equal(native(1, signal[:WINDOW], config), full[:WINDOW])
        np.testing.assert_array_equal(native(1, signal, config), full)


def test_tft_zero_startup_strided_input_and_tail_reset(native):
    cfg = _tft_config()
    interleaved = np.zeros(2 * 347, dtype=np.float64)
    interleaved[::2] = np.r_[np.zeros(20), np.linspace(0.1, 1.0, 327)]
    strided = interleaved[::2]
    first = native(2, strided, cfg)
    np.testing.assert_allclose(first[: WINDOW - 1], 60.0, rtol=0.0, atol=1e-12)
    assert np.any(first[WINDOW - 1 :] != 60.0)
    np.testing.assert_array_equal(native(2, strided[:17], cfg), first[:17])
    np.testing.assert_array_equal(native(2, strided, cfg), first)
    assert native(2, np.empty(0, dtype=np.float64), cfg).size == 0


def test_bad_inputs_and_coefficients_leave_output_untouched(native):
    signal = np.ones(4, dtype=np.float64)
    config = _ipdft_config()
    output = np.full(4, -123.0, dtype=np.float64)
    fn = native.fn
    bad_signal = signal.copy()
    bad_signal[2] = np.nan
    assert fn(1, bad_signal, 4, config, len(config), output, 4) == -3
    np.testing.assert_array_equal(output, -123.0)
    bad_config = config.copy()
    bad_config[-1] = np.inf
    assert fn(1, signal, 4, bad_config, len(bad_config), output, 4) == -3
    np.testing.assert_array_equal(output, -123.0)
    assert fn(1, signal, 4, config, len(config) - 1, output, 4) == -2
    assert fn(1, signal, 4, config, len(config), output, 3) == -1
    assert fn(9, signal, 4, config, len(config), output, 4) == -1


def test_tft_nonfinite_coefficient_rejected_before_output(native):
    signal = np.ones(3, dtype=np.float64)
    config = _tft_config()
    config[-2] = np.nan
    output = np.full(3, -7.0, dtype=np.float64)
    assert native.fn(2, signal, 3, config, len(config), output, 3) == -3
    np.testing.assert_array_equal(output, -7.0)
