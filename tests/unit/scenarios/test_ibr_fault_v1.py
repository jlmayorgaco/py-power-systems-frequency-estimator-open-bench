"""Tests for the single-event IBR fault scenario."""

import math

import numpy as np
import pytest

from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


@pytest.mark.parametrize(
    "options",
    [{}, {"mode": "step", "rocof_hz_s": None, "post_hz": 58.0}],
)
def test_phase_derivatives_match_truth_in_segment_interiors(options):
    scenario = IbrFaultV1(**options)
    out = scenario.build()
    t = out.t
    # Centered differences must not cross either discontinuity.
    interior = np.ones(t.size, dtype=bool)
    interior[[0, -1]] = False
    interior &= np.abs(t - scenario.event_s) > 2 / scenario.fs_hz
    if scenario.mode == "ramp":
        interior &= (
            np.abs(t - scenario.event_s - scenario.ramp_duration_s) > 2 / scenario.fs_hz
        )
    frequency = np.gradient(out.phi, 1 / scenario.fs_hz) / (2 * np.pi)
    rocof = np.gradient(out.f_true, 1 / scenario.fs_hz)
    np.testing.assert_allclose(frequency[interior], out.f_true[interior], atol=1e-9)
    np.testing.assert_allclose(rocof[interior], out.roco_f_true[interior], atol=1e-9)


def test_ramp_transitions_and_waveform():
    scenario = IbrFaultV1(noise_std_pu=0)
    out = scenario.build()
    before = np.searchsorted(out.t, scenario.event_s)
    end = np.searchsorted(out.t, scenario.event_s + scenario.ramp_duration_s)
    assert out.f_true[before - 1] == out.f_true[before] == 60
    assert out.f_true[end] == 58
    assert out.roco_f_true[before - 1] == out.roco_f_true[end] == 0
    assert out.roco_f_true[before] == -2
    assert out.A[before - 1] == 1
    assert out.A[before] == 0.75
    assert out.v.shape == (out.t.size, 1)
    phase_without_jump = 2 * np.pi * scenario.nominal_hz * scenario.event_s
    assert out.phi[before] == pytest.approx(phase_without_jump + math.pi / 4)
    expected = out.A * np.sin(out.phi)
    active = out.t >= scenario.event_s
    expected[active] += scenario.dc_pu * np.exp(
        -(out.t[active] - scenario.event_s) / scenario.dc_tau_s,
    )
    np.testing.assert_allclose(out.v[:, 0], expected)
    assert out.meta["schema"]["parameters"]["mode"] == "ramp"


def test_step_transitions():
    scenario = IbrFaultV1(mode="step", rocof_hz_s=None, post_hz=57)
    out = scenario.build()
    event = np.searchsorted(out.t, scenario.event_s)
    assert out.f_true[event - 1] == 60
    assert np.all(out.f_true[event:] == 57)
    assert np.all(out.roco_f_true == 0)
    assert out.phi[event] == pytest.approx(
        2 * np.pi * 60 * scenario.event_s + scenario.phase_jump_rad,
    )


@pytest.mark.parametrize(
    "options",
    [
        {"mode": "step"},
        {"mode": "step", "rocof_hz_s": None, "post_hz": 0},
        {"mode": "step", "rocof_hz_s": None, "post_hz": float("inf")},
        {"post_hz": 59},
        {"rocof_hz_s": None},
        {"rocof_hz_s": float("nan")},
        {"rocof_hz_s": -100},
        {"mode": "unknown"},
        {"fs_hz": float("inf")},
        {"duration_s": float("nan")},
        {"event_s": float("nan")},
        {"nominal_hz": float("inf")},
        {"ramp_duration_s": float("nan")},
        {"phase_jump_rad": float("inf")},
        {"dc_pu": float("nan")},
        {"dc_tau_s": 0},
        {"sag_pu": 1.1},
        {"noise_std_pu": -1},
        {"event_s": 2},
        {"seed": -1},
    ],
)
def test_invalid_parameters(options):
    with pytest.raises(ValueError):
        IbrFaultV1(**options).build()


def test_50_hz_and_reproducible_local_noise():
    scenario = IbrFaultV1(nominal_hz=50)
    first = scenario.build()
    second = scenario.build()
    different = IbrFaultV1(nominal_hz=50, seed=43).build()
    assert first.f_true[0] == 50
    assert first.f_true[-1] == 48
    assert first.state.f_nom_hz == 50
    np.testing.assert_array_equal(first.v, second.v)
    assert not np.array_equal(first.v, different.v)
