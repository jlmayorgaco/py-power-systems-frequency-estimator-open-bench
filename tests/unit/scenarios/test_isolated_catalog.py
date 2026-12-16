"""Reproducibility and isolation controls for individual perturbations."""

import numpy as np
import pytest

from openfreqbench.scenarios.g1.e3_gaussian_noise import G1_E3_Gaussian_Noise
from openfreqbench.scenarios.g2.e4_voltage_mag_step_1pct import (
    G2_E4_Voltage_Mag_Step_1pct,
)
from openfreqbench.scenarios.g3.e12_phase_jump import G3_E12_Phase_Jump
from openfreqbench.scenarios.g3.e14_noise_harmonics import G3_E14_Noise_Harmonics
from openfreqbench.scenarios.g3.e15_noise_interharmonics import (
    G3_E15_Noise_Interharmonics,
)

ISOLATED_SCENARIOS = (
    G2_E4_Voltage_Mag_Step_1pct,
    G3_E12_Phase_Jump,
    G1_E3_Gaussian_Noise,
    G3_E14_Noise_Harmonics,
    G3_E15_Noise_Interharmonics,
)


@pytest.mark.parametrize("scenario_cls", ISOLATED_SCENARIOS)
def test_isolated_variant_is_versioned_deterministic_and_single_channel(scenario_cls):
    first = scenario_cls(fs_hz=1000.0, T_s=1.0).build()
    second = scenario_cls(fs_hz=1000.0, T_s=1.0).build()
    assert first.schema["schema_version"] == "1.0.0"
    assert first.scenario_id == first.schema["scenario_id"]
    assert first.v.shape == (1000, 1)
    np.testing.assert_array_equal(first.v, second.v)
    np.testing.assert_array_equal(first.f_true, np.full(1000, 60.0))
    np.testing.assert_array_equal(first.roco_f_true, np.zeros(1000))


def test_magnitude_step_changes_envelope_only():
    result = G2_E4_Voltage_Mag_Step_1pct(fs_hz=1000.0, T_s=1.0).build()
    np.testing.assert_array_equal(result.A[result.t < 0.5], 1.0)
    np.testing.assert_array_equal(result.A[result.t >= 0.5], 1.01)
    np.testing.assert_allclose(result.phi, 2 * np.pi * 60 * result.t)
    assert result.schema["delta_pu"] == 0.01
    assert result.schema["modifiers"][0]["type"] == "magnitude_step"


def test_phase_jump_is_not_a_permanent_frequency_change():
    result = G3_E12_Phase_Jump(fs_hz=1000.0, T_s=1.0, t_jump=0.5).build()
    np.testing.assert_array_equal(result.f_true, 60.0)
    np.testing.assert_array_equal(result.roco_f_true, 0.0)
    # Counterprobe: treating the phase offset as a permanent +delta-f changes
    # the post-event phase slope, while the declared signal keeps its 60 Hz slope.
    delta_f = result.schema["jump_rad"] / (
        2 * np.pi * (result.schema["T_s"] - result.schema["t_jump"])
    )
    wrong_permanent_shift = result.phi[0] + 2 * np.pi * (60.0 + delta_f) * result.t
    post = result.t >= result.schema["t_jump"] + 0.1
    wrong_slope = np.gradient(wrong_permanent_shift, result.t)[post] / (2 * np.pi)
    true_slope = np.gradient(result.phi, result.t)[post] / (2 * np.pi)
    assert np.mean(wrong_slope) > 60.05
    np.testing.assert_allclose(true_slope, 60.0, atol=1e-10)
    assert result.schema["frequency_reference_hz"] == 60.0
    assert result.schema["modifiers"][0]["type"] == "phase_jump"


def test_spectral_perturbations_are_traceable_and_not_ibr_composites():
    harmonics = G3_E14_Noise_Harmonics(fs_hz=1000.0, T_s=0.2).build()
    interharmonics = G3_E15_Noise_Interharmonics(fs_hz=1000.0, T_s=0.2).build()
    noise = G1_E3_Gaussian_Noise(fs_hz=1000.0, T_s=0.2, seed=7).build()
    assert harmonics.schema["thd"] == 0.05
    assert harmonics.schema["harmonics"] == [3, 5, 7]
    assert interharmonics.schema["interharmonics_hz"] == [135.0, 210.0]
    assert noise.schema["seed"] == 7
    assert noise.schema["noise_sigma"] == 0.01
    clean = G1_E3_Gaussian_Noise(fs_hz=1000.0, T_s=0.2, noise_sigma=0.0).build()
    assert not np.array_equal(noise.v, clean.v)
    assert all(
        "IBR" not in scenario.scenario_id
        for scenario in (harmonics, interharmonics, noise)
    )
    assert all(
        not any("ibr" in key.lower() for key in scenario.schema)
        for scenario in (harmonics, interharmonics, noise)
    )


def test_interharmonics_reject_integer_multiples():
    with pytest.raises(ValueError, match="noninteger multiples"):
        G3_E15_Noise_Interharmonics(interharmonics=[120.0]).build()
