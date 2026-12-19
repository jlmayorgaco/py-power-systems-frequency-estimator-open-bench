"""Reconstruct phase, voltage and noise without the signal generator."""

import numpy as np
import pytest

from openfreqbench.application.research import observations
from openfreqbench.application.research_types import CASES
from openfreqbench.scenarios.matrix import _SWEEPS


def test_profile_matches_independent_equations() -> None:
    seed = 41017
    k = np.arange(20000)
    t = k / 10000
    u = (k - 5000) / 10000
    cycles = np.select(
        [k < 5000, k < 15000],
        [60 * t, 30 + 60 * u - u**2 + 1 / 8],
        default=89 + 58 * (u - 1) + 1 / 8,
    )
    frequency = np.select([k < 5000, k < 15000], [60.0, 60.0 - 2 * u], default=58.0)
    dc = np.where(k < 5000, 0, 0.15 * np.exp(-u / 0.03))
    fault = np.where(k < 5000, 1.0, 0.75) * np.sin(2 * np.pi * cycles) + dc
    sine = np.sin(120 * np.pi * t)
    normal = np.random.default_rng(seed).standard_normal(t.size)
    rng = np.random.default_rng(seed)
    events = rng.uniform(size=t.size) < 0.05
    impulses = np.zeros(t.size)
    impulses[events] = rng.exponential(scale=5, size=events.sum()) * (
        2 * rng.integers(2, size=events.sum()) - 1
    )
    waveforms = (
        fault + 0.005 * normal,
        sine + 0.01 * normal,
        sine + 0.05 * normal,
        sine + 0.1 * t * normal,
        sine + impulses,
    )
    for scenario, target in zip(CASES, waveforms, strict=True):
        time, voltage, truth, _ = observations(scenario, seed)
        np.testing.assert_array_equal(time, t)
        np.testing.assert_allclose(voltage, target, rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            truth,
            frequency if scenario == CASES[0] else 60.0,
            rtol=0,
            atol=1e-12,
        )


def test_research_refuses_registry_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(_SWEEPS[CASES[2]], "sweep_value", 0.1)
    with pytest.raises(ValueError, match="Signal parameters"):
        observations(CASES[2], 41000)
