"""Regression checks for the EKF frequency step pilot."""

import numpy as np
import pytest

from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.scenarios.g2.e1_freq_step import G2_E1_FreqStep
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


@pytest.mark.parametrize("f2_hz", [59.0, 61.0])
def test_ekf_tracks_positive_and_negative_frequency_steps(f2_hz: float) -> None:
    scenario = G2_E1_FreqStep(fs_hz=10_000.0, T_s=1.0, f1_hz=60.0, f2_hz=f2_hz)
    state = scenario.build().state
    phase_frequency = np.diff(state.phi) * state.fs_hz / (2.0 * np.pi)
    estimator = EKFFreqEstimator()
    outputs = [
        estimator.update(float(value), float(time))
        for value, time in zip(state.v[:, 0], state.t, strict=True)
    ]
    estimate = np.asarray([output.frequency_hz for output in outputs])
    valid = np.asarray([output.valid for output in outputs])

    assert np.allclose(phase_frequency[100:], state.f_true[100:-1], atol=1e-9)
    assert np.any(valid)
    # The current pilot is biased/oscillatory, but remains bounded in this local case.
    assert abs(float(np.mean(estimate[(state.t >= 0.8) & valid])) - f2_hz) < 0.5
    assert float(np.mean(valid[(state.t >= 0.7)])) > 0.95


@pytest.mark.parametrize("f2_hz", [59.0, 61.0])
def test_constant_nominal_output_fails_after_either_step(f2_hz: float) -> None:
    state = (
        G2_E1_FreqStep(fs_hz=10_000.0, T_s=1.0, f1_hz=60.0, f2_hz=f2_hz).build().state
    )
    post_step = state.t >= 0.7
    constant_output = np.full(np.count_nonzero(post_step), 60.0)

    assert np.sqrt(
        np.mean((constant_output - state.f_true[post_step]) ** 2),
    ) == pytest.approx(1.0)


def test_reproduces_ibr_prefault_residual_without_archived_trace() -> None:
    scenario = IbrFaultV1(
        duration_s=1.6,
        seed=2684470948,
        event_s=0.5,
        nominal_hz=60.0,
        mode="ramp",
        rocof_hz_s=-2.0,
        ramp_duration_s=1.0,
        sag_pu=0.75,
        phase_jump_rad=np.pi / 4,
        dc_pu=0.15,
        dc_tau_s=0.03,
        noise_std_pu=0.005,
    )
    state = scenario.build().state
    mask = (state.t >= 0.4) & (state.t < 0.5)

    def prefault_rmse(noise_free: bool = False, q_omega: float = 1.0) -> float:
        trial = scenario.noiseless().state if noise_free else state
        estimator = EKFFreqEstimator(
            config={"fs": trial.fs_hz, "q_omega": q_omega, "r": 0.01},
        )
        estimate = np.asarray(
            [
                estimator.update(float(value), float(time)).frequency_hz
                for value, time in zip(trial.v[:, 0], trial.t, strict=True)
            ],
        )
        return float(np.sqrt(np.mean((estimate[mask] - trial.f_true[mask]) ** 2)))

    assert prefault_rmse() == pytest.approx(1.148184, abs=0.005)
    assert prefault_rmse(noise_free=True) == pytest.approx(1.147776, abs=0.005)
    assert prefault_rmse(q_omega=0.1) == pytest.approx(0.107451, abs=0.01)
