"""Correlated sigma point geometry and causal replay."""

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f1_kalman.ukf import UKFEstimator
from openfreqbench.estimators.registry import EstimatorRegistry


def test_correlated_ukf_moments() -> None:
    est = UKFEstimator(config={"alpha": 0.4})
    est._P = np.array([[2.0, 1.2], [1.2, 3.0]])
    est._x = np.array([0.5, 377.0])
    points = est._sigma_points()
    delta = points - est._x
    np.testing.assert_allclose(est._Wm @ points, est._x, atol=1e-12, rtol=0)
    np.testing.assert_allclose(
        delta.T @ np.diag(est._Wc) @ delta,
        est._P,
        atol=1e-12,
        rtol=0,
    )
    lower = np.linalg.cholesky(est._P)
    assert not np.allclose(lower.T @ lower, est._P)


@pytest.mark.parametrize("name", ["CKF", "UKF"])
def test_filter_reset_and_prefix(name: str) -> None:
    est = EstimatorRegistry.build(name)
    t = np.arange(2000) / 10000
    v = np.sin(2 * np.pi * (59.5 * t + 0.5 * t**2))
    first = [est.update(x) for x in v]
    est.reset()
    second = [est.update(x) for x in v[:1500]]
    assert sum(r.valid for r in first) == len(v) - est.structural_latency_samples()
    np.testing.assert_array_equal(
        [r.frequency_hz for r in first[:1500]],
        [r.frequency_hz for r in second],
    )
