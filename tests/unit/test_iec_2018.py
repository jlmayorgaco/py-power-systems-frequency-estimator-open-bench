"""Independent boundary and time-grid controls for the measurement screen."""

import numpy as np
import pytest

from openfreqbench.metrics.iec_2018 import Profile, error_screen
from openfreqbench.scenarios.iec_2018 import signal


@pytest.mark.parametrize(
    "cls,span,edge,steady,dynamic",
    [("P", 2, 2, 0.4, 0.4), ("M", 5, 7, 0.1, 0.2)],
)
@pytest.mark.parametrize("nominal", [50, 60])
def test_limits_and_time_support(cls, span, edge, steady, dynamic, nominal):
    p = Profile(nominal, cls)
    assert p.limits(False) == (5, steady)
    assert p.limits(True) == (10, dynamic)
    for name, sign in [("rising", 1), ("falling", -1)]:
        s = signal(p, name)
        idx = s.reports
        assert len(idx) == 2 * span * nominal + 1
        assert s.time[idx[0]] == pytest.approx(1 + edge / nominal)
        np.testing.assert_allclose(
            s.frequency[idx],
            nominal + sign * np.linspace(-span, span, len(idx)),
            atol=1e-12,
            rtol=0,
        )
        np.testing.assert_allclose(
            np.diff(s.time[idx]),
            1 / nominal,
            rtol=0,
            atol=2e-15,
        )
        # Trapezoid integration is exact for each linear segment.
        phase = np.cumsum((s.frequency[1:] + s.frequency[:-1]) * np.pi / s.fs_hz)
        np.testing.assert_allclose(s.voltage[1:], np.cos(phase), atol=1e-7, rtol=0)
    for name, offset in [("low", -span), ("nominal", 0), ("high", span)]:
        s = signal(p, name)
        assert np.all(s.frequency == nominal + offset)
        assert len(s.reports) == 5 * nominal + 1
        np.testing.assert_allclose(
            s.voltage,
            np.cos(2 * np.pi * (nominal + offset) * s.time),
            atol=1e-11,
        )


@pytest.mark.parametrize(
    "limit,scale",
    [(5, 1000), (10, 1000), (0.1, 1), (0.2, 1), (0.4, 1)],
)
def test_signed_boundaries_and_absence(limit, scale):
    truth = np.array([60.0, 60.0]) if scale == 1000 else np.array([1.0, 1.0])

    def check(values):
        return error_screen(values, truth, limit=limit, scale=scale)

    assert check(truth)["rms"] == 0
    assert check(truth + np.array([-limit, limit]) / scale)["status"] == "within_limit"
    bad = check(truth - (limit + 0.001) / scale)
    assert bad["status"] == "exceeds_limit" and bad["bias"] < 0
    assert check([truth[0], np.nan])["status"] == "incomplete"
    assert check([np.inf, np.nan])["status"] == "unavailable"
    with pytest.raises(ValueError):
        check([1])
    with pytest.raises(ValueError):
        error_screen(truth, np.array([np.nan, 0]), limit=limit)
