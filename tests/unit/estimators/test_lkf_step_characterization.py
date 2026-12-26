"""Legacy characterization of the LKF frequency-step response (#295).

These assertions record a limitation of the published default LKF, not a
desirable behaviour: its output after a step follows the mean frequency since
``reset()``. Evidence and explanation are in ``docs/next/LKF295.md``. A change
to the registered estimator that breaks them changes its numerical identity.
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
F1, F2 = 60.0, 59.5
EVENT_TIMES_S = (0.25, 0.5, 1.0)


def _step_response(name: str, t0: float, seconds: float) -> tuple[np.ndarray, ...]:
    est = EstimatorRegistry.get(name)(config={"fs": FS})
    t = np.arange(int(seconds * FS)) / FS
    v = np.sin(2 * np.pi * np.where(t < t0, F1 * t, F1 * t0 + F2 * (t - t0)))
    f = np.array([est.update(float(x), i / FS).frequency_hz for i, x in enumerate(v)])
    return t, f


def _t63(t: np.ndarray, f: np.ndarray, t0: float) -> float:
    after = t >= t0
    reached = np.flatnonzero(f[after] <= F1 - 0.632 * (F1 - F2))
    assert reached.size, "63 % of the step was not reached in the record"
    return float(t[after][reached[0]] - t0)


@pytest.fixture(scope="module")
def lkf_traces() -> dict[float, tuple[np.ndarray, ...]]:
    return {t0: _step_response("LKF", t0, 3.0 * t0) for t0 in EVENT_TIMES_S}


def test_legacy_characterization_response_time_grows_with_time_since_reset(
    lkf_traces,
):
    # Measured t63/t0: 1.72. An average since reset gives 0.632/0.368 = 1.72.
    t63 = [_t63(*lkf_traces[t0], t0) for t0 in EVENT_TIMES_S]
    assert t63[0] < t63[1] < t63[2]
    for t0, value in zip(EVENT_TIMES_S, t63):
        assert value / t0 == pytest.approx(1.72, abs=0.05)


@pytest.mark.parametrize("t0", EVENT_TIMES_S)
def test_legacy_characterization_output_is_mean_frequency_since_reset(lkf_traces, t0):
    t, f = lkf_traces[t0]
    late = t >= t0 + 0.1
    mean_since_reset = F2 + (F1 - F2) * t0 / t[late]
    # Measured maximum deviation from 0.1 s after the step: 5.3e-3 Hz (t0 = 0.25 s).
    np.testing.assert_allclose(f[late], mean_since_reset, rtol=0.0, atol=1e-2)


def test_epll_control_response_time_does_not_grow_with_time_since_reset():
    # Negative control for the metric: a loop with local memory on the same input.
    early = _t63(*_step_response("EPLL", 0.25, 0.75), 0.25)
    late = _t63(*_step_response("EPLL", 1.0, 1.5), 1.0)
    assert early < 0.2
    assert late == pytest.approx(early, abs=0.02)
