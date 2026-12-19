"""Independent checks for filter review, milestone 0.5."""

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry


def test_ukf_correlated_moments_from_raw_second_moment():
    est = EstimatorRegistry.build("UKF", {"alpha": 0.5})
    covariance = np.array([[4.0, -1.5], [-1.5, 2.0]])
    center = np.array([1.0, -2.0])
    est._P = covariance.copy()
    est._x = center.copy()
    points = est._sigma_points()
    mean = sum(w * p for w, p in zip(est._Wm, points, strict=True))
    reconstructed = sum(
        w * np.outer(p - mean, p - mean) for w, p in zip(est._Wc, points, strict=True)
    )
    np.testing.assert_allclose(mean, center, atol=1e-12, rtol=0)
    np.testing.assert_allclose(reconstructed, covariance, atol=1e-12, rtol=0)
    lower = np.linalg.cholesky(covariance)
    assert not np.allclose(lower.T @ lower, covariance)


@pytest.mark.parametrize("name", ["DynamicPhasor", "TFT"])
def test_taylor_invalid_frame_clears_held_rocof(name):
    est = EstimatorRegistry.build(name, {"window_size": 256})
    t = np.arange(1024) / 10000
    tone = np.cos(2 * np.pi * 60 * t)
    trace = [est.update(v) for v in np.r_[tone, np.zeros(512)]]
    assert trace[1023].valid
    assert not trace[-1].valid
    assert np.isnan(trace[-1].rocof_hz_s)
    est.reset()
    assert not est.update(0.0).valid


@pytest.mark.parametrize("name", ["DynamicPhasor", "TFT"])
def test_taylor_first_order_has_no_rocof(name):
    est = EstimatorRegistry.build(name, {"window_size": 256, "taylor_order": 1})
    t = np.arange(512) / 10000
    out = [est.update(v) for v in np.cos(2 * np.pi * 60 * t)]
    assert out[-1].valid
    assert np.isnan(out[-1].rocof_hz_s)


@pytest.mark.parametrize("name", ["DynamicPhasor", "TFT"])
def test_nonfinite_frame_does_not_publish_valid_taylor_result(name):
    est = EstimatorRegistry.build(name, {"window_size": 256})
    v = np.cos(2 * np.pi * 60 * np.arange(256) / 10000)
    v[-1] = np.nan
    out = [est.update(x) for x in v]
    assert not out[-1].valid
    assert np.isnan(out[-1].rocof_hz_s)


def test_ckf_chunk_replay_and_reset():
    est = EstimatorRegistry.build("CKF")
    t = np.arange(1000) / 10000
    v = np.sin(2 * np.pi * (59.5 * t + 0.25 * t**2))

    def consume(values):
        return [
            (r.frequency_hz, r.valid) for r in (est.update(float(x)) for x in values)
        ]

    whole = consume(v)
    est.reset()
    chunked = consume(v[:337]) + consume(v[337:])
    np.testing.assert_array_equal(chunked, whole)
    est.reset()
    np.testing.assert_array_equal(consume(v), whole)


@pytest.mark.parametrize("lam", [0.9, 1.0])
def test_joseph_rank_one_identity_after_measured_start(lam):
    from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator

    est = RLSEstimator(
        config={
            "startup_policy": "measured-v1",
            "covariance_policy": "joseph-v1",
            "decim": 1,
            "lam": lam,
        },
    )
    history = []
    for z in np.random.default_rng(502).normal(size=25):
        prior = est._P.copy()
        theta = est._theta.copy()
        if len(history) >= 2:
            phi = np.array(history[-2:][::-1])
            scale = np.linalg.norm(phi) + 1e-12
            u, d = phi / scale, z / scale
            pu = prior @ u
            denom = lam + u @ pu
            expected_p = (prior - np.outer(pu, pu) / denom) / lam
            expected_theta = theta + pu / denom * (d - u @ theta)
        else:
            expected_p, expected_theta = prior / lam, theta
        est.update(float(z))
        np.testing.assert_allclose(est._P, expected_p, atol=1e-10, rtol=1e-10)
        np.testing.assert_allclose(est._theta, expected_theta, atol=1e-10, rtol=1e-10)
        history.append(z)
