import numpy as np
import pytest
from scripts.emt237 import analytic_at, convert

from openfreqbench.scenarios.ieee13_emt import FS, OFF, ON, STOP


def test_analytic_continuity_and_clock():
    t = np.array([0.0, 0.01, ON - 1e-9, ON, ON + 1e-9, OFF, STOP])
    v = analytic_at(t)
    np.testing.assert_allclose(v[2], v[3], atol=1e-5)
    np.testing.assert_allclose(v[3], v[4], atol=1e-5)


def test_antialias_and_absolute_event():
    rate = FS * 4
    t = np.arange(round(STOP * rate) + 1) / rate
    v = np.column_stack(
        [
            np.sin(2 * np.pi * 60 * t),
            np.sin(2 * np.pi * 7000 * t),
            (t >= ON).astype(float),
        ],
    )
    _, _, tout, sampled = convert(t, v, 4)
    assert tout[np.argmax(sampled[:, 2] >= 0.5)] == pytest.approx(ON, abs=1 / 4800)
    assert np.std(sampled[100:-100, 1]) < 0.01


def test_invalid_clock():
    with pytest.raises(ValueError):
        convert(np.array([0.0, 0.0]), np.zeros((2, 3)), 4)


@pytest.mark.parametrize(
    "t",
    [np.array([0.1, 0.5]), np.array([0.0, np.nan]), np.array([0.0, -1.0])],
)
def test_missing_or_nonfinite_solver_clock(t):
    with pytest.raises(ValueError):
        convert(t, np.zeros((len(t), 3)), 4)
