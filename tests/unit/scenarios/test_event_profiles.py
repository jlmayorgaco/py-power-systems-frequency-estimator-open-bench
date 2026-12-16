"""Analytic controls for the amplitude, islanding, sequence and sweep cases."""

import numpy as np
import pytest

from openfreqbench.scenarios.matrix import build_case
from openfreqbench.scenarios.registry import ScenarioRegistry


def test_magnitude_and_modulation_leave_phase_unchanged():
    step = build_case("G2_E5_Voltage_Mag_Step_10pct", 42)
    am = build_case("G3_E10_AM_Modulation", 42)
    np.testing.assert_array_equal(step.A, np.where(step.t < 0.5, 1.0, 1.1))
    np.testing.assert_allclose(am.A, 1 + 0.1 * np.sin(10 * np.pi * am.t))
    for case in (step, am):
        np.testing.assert_allclose(case.phi, 2 * np.pi * 60 * case.t)
        np.testing.assert_allclose(case.v[:, 0], case.A * np.sin(case.phi))
        np.testing.assert_array_equal(case.f_true, 60)


def test_islanding_integrates_from_physical_event_between_samples():
    event = 0.50004
    case = ScenarioRegistry.build(
        "G4_E16_Composite_Islanding",
        {"t_event": event, "v_sag_pu": 0.25, "rocof_hz_s": -3.0},
    ).build()
    elapsed = np.maximum(case.t - event, 0)
    np.testing.assert_array_equal(case.A, np.where(case.t < event, 1, 0.75))
    np.testing.assert_allclose(case.f_true, 60 - 3 * elapsed)
    np.testing.assert_allclose(case.phi, 2 * np.pi * (60 * case.t - 1.5 * elapsed**2))
    np.testing.assert_array_equal(case.roco_f_true, np.where(case.t < event, 0, -3))


def test_multi_event_changes_persist_and_noise_grows_by_20_db():
    case = build_case("G4_E17_Multi_Event_Profile", 42)
    np.testing.assert_array_equal(case.A, np.where(case.t < 0.5, 1, 1.05))
    np.testing.assert_array_equal(case.f_true, np.where(case.t < 1.5, 60, 60.5))
    phase = 2 * np.pi * (60 * case.t + 0.5 * np.maximum(case.t - 1.5, 0))
    np.testing.assert_allclose(case.phi, phase)
    residual = case.v[:, 0] / case.A - np.sin(phase)
    for mask, snr in ((case.t < 2.5, 60), (case.t >= 2.5, 40)):
        assert -10 * np.log10(2 * np.mean(residual[mask] ** 2)) == pytest.approx(
            snr,
            abs=0.2,
        )
    other = build_case("G4_E17_Multi_Event_Profile", 43)
    assert not np.array_equal(case.v, other.v)
    np.testing.assert_array_equal(case.f_true, other.f_true)


def test_sweep_aliases_select_realizations_with_common_noise():
    phase_name = "G5_E19_Phase_Jump_Sweep"
    noise_name = "G5_E20_SNR_Sweep"
    phase = build_case(phase_name, 42)
    noise = build_case(noise_name, 42)
    assert phase.schema["sweep_value"] == np.pi / 4
    assert noise.schema["sweep_value"] == 0.05
    smaller = (
        ScenarioRegistry.build(phase_name)
        .set_montecarlo_tuning({"jump_rad": -0.1})
        .build()
    )
    np.testing.assert_allclose(
        phase.phi - smaller.phi,
        np.where(phase.t < 0.5, 0, np.pi / 4 + 0.1),
    )
    louder = (
        ScenarioRegistry.build(noise_name)
        .set_montecarlo_tuning({"noise_sigma": 0.1})
        .build()
    )
    clean = np.sin(noise.phi)
    np.testing.assert_allclose(
        louder.v[:, 0] - clean,
        2 * (noise.v[:, 0] - clean),
        atol=1e-14,
    )
    assert noise.schema["noise_sigma"] == 0.05
    assert louder.schema["noise_sigma"] == 0.1
    assert (noise.v[:, 0] - clean).std() == pytest.approx(0.05, rel=0.02)


def test_ramp_clamps_in_both_directions():
    case = ScenarioRegistry.build(
        "G2_E2_FreqRamp",
        {"ramp_rate_hzs": -4.0, "df_max_hz": 1.0},
    ).build()
    np.testing.assert_array_equal(case.f_true[case.t >= 0.75], 59)
    np.testing.assert_array_equal(case.roco_f_true[case.t >= 0.75], 0)


@pytest.mark.parametrize(
    ("name", "params", "message"),
    [
        ("G2_E5_Voltage_Mag_Step_10pct", {"delta_pu": np.nan}, "delta_pu"),
        ("G2_E5_Voltage_Mag_Step_10pct", {"t_step": 2}, "t_step"),
        ("G3_E10_AM_Modulation", {"mod_depth": 1.1}, "mod_depth"),
        ("G3_E10_AM_Modulation", {"mod_freq_hz": -1}, "mod_freq_hz"),
        ("G3_E10_AM_Modulation", {"fs_hz": 128}, "fs_hz"),
        ("G4_E16_Composite_Islanding", {"v_sag_pu": 1.1}, "v_sag_pu"),
        ("G4_E16_Composite_Islanding", {"rocof_hz_s": -30}, "rocof_hz_s"),
        ("G4_E17_Multi_Event_Profile", {"t_events": [1, 1, 2]}, "t_events"),
        ("G4_E17_Multi_Event_Profile", {"t_events": [1, 2]}, "t_events"),
        ("G5_E19_Phase_Jump_Sweep", {"sweep_value": np.inf}, "jump_rad"),
        ("G5_E20_SNR_Sweep", {"sweep_value": -0.2}, "noise_sigma"),
        ("G5_E20_SNR_Sweep", {"T_s": 0}, "T_s"),
    ],
)
def test_invalid_parameters_identify_the_control(name, params, message):
    with pytest.raises(ValueError, match=message):
        ScenarioRegistry.build(name, params).build()
