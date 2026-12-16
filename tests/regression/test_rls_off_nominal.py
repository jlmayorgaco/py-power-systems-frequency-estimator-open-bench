"""Off-nominal AR(2) RLS checks; metrics use Hz and explicit valid windows.

The estimator identifies a1=2*cos(2*pi*f*decim/fs), a2=-1 and converts
acos(a1/2) back to Hz. This test uses lambda=0.99, a 20-estimate moving
average and decimation 10 at 10 kHz; all phases and windows are deterministic.
"""

import math

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator

FS_HZ = 10_000.0
CONFIG = {"fs": FS_HZ, "lam": 0.99, "win_smooth": 20, "decim": 10}


def _run(signal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    estimator = RLSEstimator(config=CONFIG)
    output = [estimator.update(float(sample)) for sample in signal]
    return (
        np.array([item.frequency_hz for item in output]),
        np.array([item.valid for item in output], dtype=bool),
    )


def _errors(
    estimate: np.ndarray,
    valid: np.ndarray,
    truth: np.ndarray,
    time: np.ndarray,
    start: float,
    stop: float,
):
    selected = (time >= start) & (time < stop)
    observed = selected & valid & np.isfinite(estimate) & np.isfinite(truth)
    error = estimate[observed] - truth[observed]
    return int(observed.sum()), float(np.sqrt(np.mean(error**2))), float(np.mean(error))


@pytest.mark.parametrize("frequency_hz", [59.4, 60.6])
@pytest.mark.parametrize("phase_rad", [0.0, math.pi / 3])
def test_steady_off_nominal_rmse_bias_and_constant_60hz_counterexample(
    frequency_hz,
    phase_rad,
    record_property,
):
    duration_s = 3.0
    time = np.arange(round(duration_s * FS_HZ), dtype=float) / FS_HZ
    voltage = np.sin(2 * np.pi * frequency_hz * time + phase_rad)
    estimate, valid = _run(voltage)
    coverage, rmse_hz, bias_hz = _errors(
        estimate,
        valid,
        np.full(time.shape, frequency_hz),
        time,
        2.0,
        3.0,
    )
    constant_60_rmse_hz = abs(60.0 - frequency_hz)
    record_property("frequency_hz", frequency_hz)
    record_property("phase_rad", phase_rad)
    record_property("window_s", "[2.0, 3.0)")
    record_property("valid_samples", coverage)
    record_property("rmse_hz", rmse_hz)
    record_property("bias_hz", bias_hz)
    assert coverage == 10_000
    assert rmse_hz < 0.01
    assert abs(bias_hz) < 0.01
    # A nominal-frequency passthrough fails the prespecified 0.01 Hz tolerance.
    assert constant_60_rmse_hz > 0.5
    assert constant_60_rmse_hz >= 50 * rmse_hz


@pytest.mark.parametrize("step_delta_hz", [-0.6, 0.6])
def test_frequency_step_tracks_both_signs_with_pretransient_and_settled_windows(
    step_delta_hz,
):
    duration_s, event_s = 5.0, 2.5
    time = np.arange(round(duration_s * FS_HZ), dtype=float) / FS_HZ
    truth = np.where(time < event_s, 60.0, 60.0 + step_delta_hz)
    phase = 2 * np.pi * (60.0 * time + step_delta_hz * np.maximum(time - event_s, 0.0))
    estimate, valid = _run(np.sin(phase))

    pre = _errors(estimate, valid, truth, time, 2.0, event_s)
    immediate = _errors(estimate, valid, truth, time, event_s, event_s + 0.2)
    settled = _errors(estimate, valid, truth, time, 4.0, 5.0)
    assert pre[0] == 5_000 and settled[0] == 10_000
    assert pre[1] < 0.01 and abs(pre[2]) < 0.01
    assert immediate[0] == 2_000
    assert settled[1] < 0.01 and abs(settled[2]) < 0.01
    settled_mean = float(np.mean(estimate[(time >= 4.0) & valid]))
    assert (settled_mean - 60.0) * step_delta_hz > 0
    assert settled_mean == pytest.approx(60.0 + step_delta_hz, abs=0.01)
