"""Analytical controls for sample-aligned metrics."""

import numpy as np
import pytest

from openfreqbench.metrics.errors import fe, rfe, tolerance_mask, total_delay, tve


def test_frequency_error_and_inclusive_mask():
    assert fe(59.5, 60.0) == 0.5
    values = fe([59.5, 60.1, 61.0, np.nan], 60.0)
    np.testing.assert_allclose(values, [0.5, 0.1, 1, np.nan])
    np.testing.assert_array_equal(
        tolerance_mask(values, 0.5),
        [True, True, False, False],
    )
    with pytest.raises(ValueError):
        tolerance_mask(values, -1)
    with pytest.raises(ValueError):
        fe([60.0], np.ones((2, 1)))


def test_linear_ramp_rocof_and_gap():
    t = np.arange(100) / 1000
    derivative = np.gradient(60 + 2 * t, t)
    derivative[9] = np.nan
    errors = rfe(derivative, 2.0)
    assert np.isnan(errors[9])
    assert np.nanmax(errors) < 1e-9


def test_complex_tve_percent_and_undefined_reference():
    assert tve(1.005j, 1j) == pytest.approx(0.5)
    np.testing.assert_allclose(
        tve([1j, 2, 1, np.nan], [1, 2, 0, 1]),
        [100 * np.sqrt(2), 0, np.nan, np.nan],
    )
    with pytest.raises(ValueError):
        tve([0, 1], [1])


def test_signed_delivery_time_and_missing_delivery():
    np.testing.assert_allclose(
        total_delay([0.013, 0.009, np.nan], 0.01),
        [0.003, -0.001, np.nan],
    )
