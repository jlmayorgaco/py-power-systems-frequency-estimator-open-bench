"""Tests for the versioned dynamic scenario catalog controls."""

import numpy as np
import pytest

from openfreqbench.scenarios.g1.dynamic_catalog_v1 import G1_DynamicCatalogV1


@pytest.mark.parametrize("nominal_hz", [50.0, 60.0])
@pytest.mark.parametrize("mode", ["tone", "step", "ramp"])
def test_frequency_and_phase_derivative_for_both_nominals(nominal_hz, mode):
    event_s = 0.25
    ramp_duration_s = 0.5
    scenario = G1_DynamicCatalogV1(
        fs_hz=1000.0,
        duration_s=1.0,
        nominal_hz=nominal_hz,
        mode=mode,
        event_s=event_s,
        step_delta_hz=0.5,
        ramp_rate_hz_s=1.0,
        ramp_duration_s=ramp_duration_s,
    ).build()
    phase_frequency = np.gradient(scenario.phi, scenario.t) / (2 * np.pi)
    interior = np.ones(scenario.t.shape, dtype=bool)
    if mode == "step":
        interior &= np.abs(scenario.t - event_s) > 2 / scenario.fs_hz
    elif mode == "ramp":
        interior &= np.abs(scenario.t - event_s) > 2 / scenario.fs_hz
        interior &= (
            np.abs(scenario.t - (event_s + ramp_duration_s)) > 2 / scenario.fs_hz
        )
    np.testing.assert_allclose(
        phase_frequency[interior],
        scenario.f_true[interior],
        atol=1e-6,
    )
    assert scenario.schema["scenario_id"] == "G1_DynamicCatalog_v1"
    assert scenario.schema["scenario_version"] == "1.0.0"
    assert scenario.schema["units"]["frequency"] == "Hz"


@pytest.mark.parametrize("delta_hz", [-1.0, 1.0])
def test_frequency_step_supports_both_signs_with_continuous_phase(delta_hz):
    event = 0.4
    result = G1_DynamicCatalogV1(
        fs_hz=1000.0,
        duration_s=1.0,
        mode="step",
        event_s=event,
        step_delta_hz=delta_hz,
    ).build()
    index = round(event * result.fs_hz)
    assert result.f_true[index - 1] == 60.0
    assert result.f_true[index] == 60.0 + delta_hz
    assert result.phi[index] == pytest.approx(
        result.phi[index - 1] + 2 * np.pi * 60.0 / result.fs_hz,
    )
    assert np.all(result.roco_f_true == 0.0)


@pytest.mark.parametrize("rate_hz_s", [-2.0, 2.0])
def test_ramp_supports_both_signs_and_reference_is_not_constant(rate_hz_s):
    event, duration = 0.2, 0.5
    result = G1_DynamicCatalogV1(
        fs_hz=1000.0,
        duration_s=1.0,
        mode="ramp",
        event_s=event,
        ramp_rate_hz_s=rate_hz_s,
        ramp_duration_s=duration,
    ).build()
    active = (result.t > event + 0.05) & (result.t < event + duration - 0.05)
    assert np.allclose(
        result.f_true[active],
        60.0 + rate_hz_s * (result.t[active] - event),
    )
    assert np.allclose(result.roco_f_true[active], rate_hz_s)
    assert np.all(np.diff(result.f_true[active]) * rate_hz_s > 0)
    assert not np.allclose(result.f_true[active], 60.0)


def test_noise_repeats_exactly_for_the_same_seed():
    args = {
        "fs_hz": 1000.0,
        "duration_s": 0.2,
        "event_s": 0.1,
        "noise_std_pu": 0.01,
        "seed": 42,
    }
    first = G1_DynamicCatalogV1(**args).build()
    second = G1_DynamicCatalogV1(**args).build()
    np.testing.assert_array_equal(first.v, second.v)
    assert not np.array_equal(
        first.v,
        G1_DynamicCatalogV1(**{**args, "seed": 43}).build().v,
    )


def test_nonpositive_final_frequency_is_rejected():
    with pytest.raises(ValueError, match="nonpositive frequency"):
        G1_DynamicCatalogV1(
            mode="ramp",
            ramp_rate_hz_s=-100.0,
            ramp_duration_s=1.0,
        ).build()
