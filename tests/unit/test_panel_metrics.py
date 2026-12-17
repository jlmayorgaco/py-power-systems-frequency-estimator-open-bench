"""Independent checks for fixed-panel scoring and paired resampling."""

import numpy as np
import pytest

from openfreqbench.metrics.panel import paired, score


def test_windows_and_units() -> None:
    f = np.full(8001, 60.0)
    y = np.broadcast_to(f, (16, 8001)).copy()
    y[:, 2800:3000] += 0.01
    y[:, 3000] += 100
    y[:, 3001:3201] += 0.02
    y[:, 3201:4001] += 0.03
    y[:, 4001:6001] += 0.04
    y[:, 6001:8001] += 0.05
    y[:, :2000] += 0.06
    scores = score(y, f)
    for key, value in {
        "pre": 10,
        "onset": 20,
        "early": 30,
        "recovery": 40,
        "late": 50,
        "startup_mhz": 60,
        "post": np.sqrt(
            (200 * 20**2 + 800 * 30**2 + 2000 * 40**2 + 2000 * 50**2) / 5000,
        ),
        "peak_mhz": 50,
        "bias_mhz": (200 * 20 + 800 * 30 + 2000 * 40 + 2000 * 50) / 5000,
        "exposure_ms": 0,
        "recovery_ms": 0.1,
        "acquisition_ms": 0,
    }.items():
        np.testing.assert_allclose(scores[key], value, atol=1e-8)
    for key in ("pre", "onset", "early", "recovery", "late", "post", "startup"):
        np.testing.assert_array_equal(scores[f"{key}_shared"], np.ones(16))


def test_shared_support_and_marginal_coverage() -> None:
    f = np.full(8001, 60.0)
    y = np.broadcast_to(f, (16, 8001)).copy()
    y[0, 2800:2810] = np.nan
    y[1, 0:100] = np.inf
    s = score(y, f)
    np.testing.assert_allclose(s["pre_shared"], 0.95)
    np.testing.assert_allclose(s["pre"], 0)
    assert s["pre_coverage"][0] == 0.95
    assert s["pre_coverage"][1] == 1
    assert s["startup_coverage"][1] == 0.95
    assert s["acquisition_ms"][1] == 10
    y[2, 2810] = np.nan
    s = score(y, f)
    assert np.isnan(s["pre"]).all()
    np.testing.assert_allclose(s["pre_shared"], 189 / 200)
    y[3] = np.nan
    s = score(y, f)
    assert np.isnan(s["post"]).all()
    assert np.isnan(s["acquisition_ms"][3])
    assert (s["post_shared"] == 0).all()


def test_recovery_requires_contiguous_dwell() -> None:
    f = np.zeros(8001)
    y = np.full((16, 8001), 0.6)
    y[:, 3010:3209] = 0.05
    y[:, 3300:3500] = 0.05
    y[1, 3400] = np.nan
    s = score(y, f)
    # The missing sample interrupts the common run for every method.
    assert np.isnan(s["recovery_ms"]).all()
    assert s["exposure_ms"][0] == pytest.approx((5000 - 199 - 200) / 10)
    y[1, 3400] = 0.05
    s = score(y, f)
    np.testing.assert_allclose(s["recovery_ms"], 30)


def test_paired_matches_independent_bootstrap() -> None:
    x = np.column_stack((np.arange(60), np.arange(60) * -2, np.ones(60))).astype(float)
    x[5, 2] = np.nan
    mean, lo, hi, se = paired(x)
    indices = np.random.default_rng(2092026).integers(60, size=(10000, 60))
    for col in range(2):
        draws = x[indices, col].mean(axis=1)
        assert mean[col] == pytest.approx(x[:, col].mean())
        np.testing.assert_allclose(
            [lo[col], hi[col]],
            np.percentile(draws, [2.5, 97.5]),
        )
        assert se[col] == pytest.approx(x[:, col].std(ddof=1) / np.sqrt(60))
    assert all(np.isnan(a[2]) for a in (mean, lo, hi, se))


def test_invalid_shapes_and_types() -> None:
    with pytest.raises(ValueError):
        score(np.zeros((15, 8001)), np.zeros(8001))
    with pytest.raises(ValueError):
        score(np.zeros((16, 8001), dtype=complex), np.zeros(8001))
    with pytest.raises(ValueError):
        paired(np.zeros((59, 2)))
    with pytest.raises(ValueError):
        paired(np.ma.array(np.zeros((60, 2))))


def test_short_history_and_roundoff_bounds() -> None:
    f = np.full(6001, 60.0)
    y = np.full((16, 6001), 60.1)
    y[:, :1000] = 60.5
    y[:, 1000] = 1.0e4
    data = score(y, f)
    np.testing.assert_allclose(data["pre"], 500.0)
    np.testing.assert_allclose(data["startup_mhz"], 500.0)
    np.testing.assert_allclose(data["post"], 100.0)
    np.testing.assert_allclose(data["recovery_ms"], 0.1)
    y[:, 1001:] = 60.100001
    assert np.isnan(score(y, f)["recovery_ms"]).all()
    with pytest.raises(ValueError):
        score(y.astype(bool), f)
