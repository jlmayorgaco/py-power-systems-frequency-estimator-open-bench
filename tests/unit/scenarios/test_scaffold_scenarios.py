"""Scenario metadata, registration, and build contracts."""

from __future__ import annotations

import pytest

from openfreqbench.scenarios.g1.e1_pure_50hz import G1_E1_Pure_50Hz
from openfreqbench.scenarios.g1.e2_pure_60hz import G1_E2_Pure_60Hz
from openfreqbench.scenarios.g1.e3_gaussian_noise import G1_E3_Gaussian_Noise
from openfreqbench.scenarios.g1.e4_gaussian_noise_sweep import (
    G1_E4_Gaussian_Noise_Sweep,
)
from openfreqbench.scenarios.g2.e4_voltage_mag_step_1pct import (
    G2_E4_Voltage_Mag_Step_1pct,
)
from openfreqbench.scenarios.g2.e5_voltage_mag_step_10pct import (
    G2_E5_Voltage_Mag_Step_10pct,
)
from openfreqbench.scenarios.g2.e6_freq_step_59p5 import G2_E6_Freq_Step_60_to_59p5
from openfreqbench.scenarios.g2.e7_freq_step_55 import G2_E7_Freq_Step_60_to_55
from openfreqbench.scenarios.g2.e8_fast_ramp import G2_E8_Fast_Ramp_plus5Hzs
from openfreqbench.scenarios.g2.e9_slow_ramp import G2_E9_Slow_Ramp_minus0p5Hzs
from openfreqbench.scenarios.g3.e10_am_modulation import G3_E10_AM_Modulation
from openfreqbench.scenarios.g3.e11_fm_modulation import G3_E11_FM_Modulation
from openfreqbench.scenarios.g3.e12_phase_jump import G3_E12_Phase_Jump
from openfreqbench.scenarios.g3.e13_impulsive_outliers import G3_E13_Impulsive_Outliers
from openfreqbench.scenarios.g3.e14_noise_harmonics import G3_E14_Noise_Harmonics
from openfreqbench.scenarios.g3.e15_noise_interharmonics import (
    G3_E15_Noise_Interharmonics,
)
from openfreqbench.scenarios.g4.e16_composite_islanding import (
    G4_E16_Composite_Islanding,
)
from openfreqbench.scenarios.g4.e17_multi_event_profile import (
    G4_E17_Multi_Event_Profile,
)
from openfreqbench.scenarios.g4.e18_chamorro_event import ChamorroFaultScenario
from openfreqbench.scenarios.g5.e19_phase_jump_sweep import G5_E19_Phase_Jump_Sweep
from openfreqbench.scenarios.g5.e20_snr_sweep import G5_E20_SNR_Sweep

IMPLEMENTED_CLASSES = [
    G1_E1_Pure_50Hz,
    G1_E2_Pure_60Hz,
    G1_E3_Gaussian_Noise,
    G1_E4_Gaussian_Noise_Sweep,
    G2_E6_Freq_Step_60_to_59p5,
    G2_E7_Freq_Step_60_to_55,
    G2_E8_Fast_Ramp_plus5Hzs,
    G2_E9_Slow_Ramp_minus0p5Hzs,
    G3_E11_FM_Modulation,
    G3_E12_Phase_Jump,
    G3_E13_Impulsive_Outliers,
    G3_E14_Noise_Harmonics,
]

STUB_CLASSES = [
    G2_E4_Voltage_Mag_Step_1pct,
    G2_E5_Voltage_Mag_Step_10pct,
    G3_E10_AM_Modulation,
    G3_E15_Noise_Interharmonics,
    G4_E16_Composite_Islanding,
    G4_E17_Multi_Event_Profile,
    G5_E19_Phase_Jump_Sweep,
    G5_E20_SNR_Sweep,
]

ALL_CLASSES = [*IMPLEMENTED_CLASSES, *STUB_CLASSES, ChamorroFaultScenario]


def _scenario_id(cls):
    return cls.__name__


@pytest.mark.parametrize("cls", ALL_CLASSES, ids=_scenario_id)
class TestScenarioContract:
    def test_metadata_and_registration(self, cls):
        from openfreqbench.scenarios.registry import ScenarioRegistry

        scenario = cls()
        assert isinstance(scenario.scenario_id, str) and scenario.scenario_id
        assert scenario.fs_hz > 0
        assert ScenarioRegistry.get(scenario.scenario_id) is cls

    def test_configuration(self, cls):
        scenario = cls()
        configured = scenario.configure(fs_hz=8000.0)
        assert configured is not scenario
        assert configured.fs_hz == 8000.0
        assert scenario.fs_hz != configured.fs_hz
        with pytest.raises(AttributeError):
            scenario.configure(unknown_parameter=1)

    def test_montecarlo_tuning(self, cls):
        scenario = cls()
        configured = scenario.set_montecarlo_tuning({})
        assert configured is not scenario
        if "seed" in scenario.tuning_map:
            tuned = scenario.set_montecarlo_tuning({"seed": 42})
            assert tuned.seed == 42
        with pytest.raises(ValueError):
            scenario.set_montecarlo_tuning({"unknown_alias": 1})


@pytest.mark.parametrize("cls", IMPLEMENTED_CLASSES, ids=_scenario_id)
def test_implemented_scenario_output(cls):
    import numpy as np

    scenario = cls()
    output = scenario.build()
    n = max(2, round(scenario.T_s * scenario.fs_hz))
    assert isinstance(output.scenario_id, str) and output.scenario_id
    assert output.meta["scenario_id"] == output.scenario_id
    assert isinstance(output.meta["schema"], dict) and output.meta["schema"]
    assert output.fs_hz == scenario.fs_hz
    assert output.seed == scenario.seed
    assert output.v.shape == (n, 1)
    for values in (output.t, output.f_true, output.phi, output.A, output.v):
        assert np.isfinite(values).all()
    for values in (output.t, output.f_true, output.phi, output.A):
        assert values.shape == (n,)
    np.testing.assert_allclose(output.t, np.arange(n) / scenario.fs_hz)


@pytest.mark.parametrize("cls", STUB_CLASSES, ids=_scenario_id)
def test_stub_build_raises_not_implemented(cls):
    with pytest.raises(NotImplementedError):
        cls().build()


def test_chamorro_missing_dataset(tmp_path):
    scenario = ChamorroFaultScenario(csv_path=str(tmp_path / "missing.csv"))
    with pytest.raises(FileNotFoundError, match="Missing massive IEEE dataset"):
        scenario.build()


def test_chamorro_playback(tmp_path):
    import numpy as np

    csv_path = tmp_path / "playback.csv"
    csv_path.write_text("time,va,vb\n0,1,2\n0.0001,3,4\n0.0002,5,6\n", encoding="utf-8")
    scenario = ChamorroFaultScenario(csv_path=str(csv_path))
    output = scenario.build()
    assert output.scenario_id == scenario.scenario_id
    assert output.meta["schema"]["csv_path"] == str(csv_path)
    np.testing.assert_array_equal(output.v[:, 0], [1, 3, 5])
    np.testing.assert_allclose(output.t, np.arange(3) / scenario.fs_hz)
    assert np.isnan(output.f_true).all()


def test_all_scenarios_in_registry():
    from openfreqbench.scenarios.registry import ScenarioRegistry

    registered = set(ScenarioRegistry.list_names())
    expected = {cls().scenario_id for cls in ALL_CLASSES}
    assert not expected - registered


def test_total_registered_scenario_count():
    from openfreqbench.scenarios.registry import ScenarioRegistry

    assert len(ScenarioRegistry.list_names()) >= 22
