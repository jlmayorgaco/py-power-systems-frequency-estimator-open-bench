"""Independent weighted batch checks for the opt-in RLS covariance policy."""

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator


@pytest.mark.parametrize("lam", [0.85, 0.99, 1.0])
@pytest.mark.parametrize("startup", ["padded-v1", "measured-v1"])
def test_joseph_matches_weighted_batch(lam: float, startup: str) -> None:
    est = RLSEstimator(
        config={
            "covariance_policy": "joseph-v1",
            "startup_policy": startup,
            "lam": lam,
            "decim": 1,
        },
    )
    theta0 = est._theta.copy()
    signal = np.random.default_rng(250).normal(size=45)
    signal[:5] = [0.0, 1e-10, 1e-10 + 1e-15, 1e-10, 0.0]
    history = [0.0, 0.0] if startup == "padded-v1" else []
    rows = []
    for tick, z in enumerate(signal, 1):
        if len(history) >= 2:
            phi = np.array([history[-1], history[-2]])
            scale = np.linalg.norm(phi) + 1e-12
            rows.append((tick, phi / scale, z / scale))
        history.append(z)
        est.update(float(z))
        # Information matrix and vector of the exponentially weighted objective.
        prior = np.eye(2) * (lam**tick / 100.0)
        info = prior.copy()
        rhs = prior @ theta0
        for t, phi, target in rows:
            weight = lam ** (tick - t)
            info += weight * np.outer(phi, phi)
            rhs += weight * phi * target
        expected_p = np.linalg.solve(info, np.eye(2))
        expected_theta = np.linalg.solve(info, rhs)
        np.testing.assert_allclose(est._P, expected_p, rtol=2e-10, atol=2e-9)
        np.testing.assert_allclose(est._theta, expected_theta, rtol=2e-9, atol=2e-8)
        np.testing.assert_allclose(est._P, est._P.T, atol=1e-12)
        assert np.linalg.eigvalsh(est._P).min() > 0


def test_joseph_long_clean_sequence_and_reset() -> None:
    config = {
        "covariance_policy": "joseph-v1",
        "startup_policy": "measured-v1",
        "decim": 1,
    }
    est = RLSEstimator(config=config)
    initial = est._theta.copy()
    for k in range(12000):
        est.update(float(np.cos(2 * np.pi * 59.3 * k / 10000 + 0.37)))
        assert np.linalg.eigvalsh(est._P).min() > 0
    assert np.max(np.linalg.eigvalsh(est._P)) < 101
    est.reset()
    np.testing.assert_array_equal(est._theta, initial)
    np.testing.assert_array_equal(est._P, 100 * np.eye(2))
    assert not est._y_sr
    assert not est._f_buf


def test_default_matches_explicit_legacy() -> None:
    default = RLSEstimator(config={"decim": 1})
    legacy = RLSEstimator(config={"decim": 1, "covariance_policy": "legacy-v1"})
    for z in np.random.default_rng(12).normal(size=100):
        actual = default.update(float(z))
        expected = legacy.update(float(z))
        assert actual.frequency_hz == expected.frequency_hz
        assert actual.valid == expected.valid
        np.testing.assert_array_equal(default._theta, legacy._theta)
        np.testing.assert_array_equal(default._P, legacy._P)


@pytest.mark.parametrize("lam", [0, -0.1, 1.01, float("nan"), float("inf")])
def test_joseph_rejects_invalid_lambda(lam: float) -> None:
    with pytest.raises(ValueError):
        RLSEstimator(config={"covariance_policy": "joseph-v1", "lam": lam})


def test_unknown_policy_rejected() -> None:
    with pytest.raises(ValueError):
        RLSEstimator(config={"covariance_policy": "unknown"})


@pytest.mark.parametrize("z", [float("nan"), float("inf"), -float("inf")])
def test_joseph_rejects_nonfinite_input(z: float) -> None:
    est = RLSEstimator(config={"covariance_policy": "joseph-v1", "decim": 1})
    with pytest.raises(ValueError):
        est.update(z)


def test_joseph_rejects_invalid_covariance() -> None:
    est = RLSEstimator(config={"covariance_policy": "joseph-v1", "decim": 1})
    est.update(1.0)
    est._P = np.diag([-1.0, 0.0])
    with pytest.raises(FloatingPointError):
        est.update(1.0)
