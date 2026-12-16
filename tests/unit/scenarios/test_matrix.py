"""Full-length registry builds, observation contracts and physical controls."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from openfreqbench.core.errors import TuningFirewallError
from openfreqbench.scenarios.matrix import build_case
from openfreqbench.scenarios.registry import ScenarioRegistry

REPLAY = "G4_E18_Chamorro_Event"
CASE7 = Path(__file__).resolve().parents[3] / "legacy_sgsma" / "chamorro_case7_3ph.csv"
DURATION_S = {
    "G1_E1_Pure_50Hz": 5,
    "G1_E1_1_Pure_60Hz": 5,
    "G1_E2_Gaussian_Noise": 2,
    "G1_E2_Gaussian_Noise_Sweep": 2,
    "G2_E1_FreqStep": 1,
    "G2_E2_FreqRamp": 2,
    "G2_E4_Voltage_Mag_Step_1pct": 2,
    "G2_E5_Voltage_Mag_Step_10pct": 2,
    "G2_E6_Freq_Step_60_to_59p5": 2,
    "G2_E7_Freq_Step_60_to_55": 2,
    "G2_E8_Fast_Ramp_plus5Hzs": 3,
    "G2_E9_Slow_Ramp_minus0p5Hzs": 5,
    "G3_E10_AM_Modulation": 2,
    "G3_E11_FM_Modulation": 2,
    "G3_E12_Phase_Jump": 2,
    "G3_E13_Impulsive_Outliers": 2,
    "G3_E14_Noise_Harmonics": 2,
    "G3_E15_Noise_Interharmonics": 2,
    "G4_E16_Composite_Islanding": 3,
    "G4_E17_Multi_Event_Profile": 4,
    "G5_E19_Phase_Jump_Sweep": 2,
    "G5_E20_SNR_Sweep": 2,
    "IBR_Fault_v1": 2,
    "IBR_MultiEvent": 5,
    "IBR_Nightmare": 5,
    "OOBIInterference": 5,
    "UnbalancedSag": 5,
}


def test_registry_names_and_tuning_firewall():
    assert set(ScenarioRegistry.list_names()) == {*DURATION_S, REPLAY}
    training = set(ScenarioRegistry.list_tuning_names())
    assert len(training) == 6
    for name in ScenarioRegistry.list_names():
        if name in training:
            ScenarioRegistry.check_tuning_allowed(name)
        else:
            with pytest.raises(TuningFirewallError):
                ScenarioRegistry.check_tuning_allowed(name)


@pytest.mark.parametrize(("name", "seconds"), DURATION_S.items())
def test_complete_synthetic_case(name, seconds):
    case = build_case(name, 42)
    repeat = build_case(name, 42)
    n = seconds * 10_000
    assert case.scenario_id == case.schema["scenario_id"] == name
    assert case.schema["input_kind"] == "synthetic"
    assert case.schema["reference_kind"] == "analytic"
    assert case.schema["voltage_unit"] == "pu"
    assert case.schema["time_unit"] == "s"
    assert case.schema["frequency_unit"] == "Hz"
    assert case.seed == case.schema["seed"] == 42
    assert case.fs_hz == 10_000
    assert case.schema["duration_s"] == seconds
    assert case.schema["reference_version"] == "0.4.0"
    assert case.f_nom_hz == (50 if name == "G1_E1_Pure_50Hz" else 60)
    assert case.v.shape == (n, 1)
    assert case.sample_valid.all() and case.reference_valid.all()
    np.testing.assert_allclose(case.t, np.arange(n) / case.fs_hz, atol=1e-14, rtol=0)
    np.testing.assert_array_equal(case.v, repeat.v)
    for key in ("t", "phi", "A", "f_true", "roco_f_true"):
        values = getattr(case.state, key)
        assert values.shape == (n,) and np.isfinite(values).all()
        np.testing.assert_array_equal(values, getattr(repeat.state, key))
    # Compare interval means outside the two intervals touching each event.
    eligible = np.ones(n - 1, dtype=bool)
    for event_s in case.schema["event_times_s"]:
        i = np.searchsorted(case.t, event_s)
        assert 0 < i < n
        eligible[i - 1 : i + 1] = False
    assert eligible.sum() > 0.99 * n
    for integrated, derivative, tol in (
        (case.phi / (2 * np.pi), case.f_true, 1e-6),
        (case.f_true, case.roco_f_true, 2e-5),
    ):
        rate = np.diff(integrated) / np.diff(case.t)
        expected = (derivative[1:] + derivative[:-1]) / 2
        np.testing.assert_allclose(rate[eligible], expected[eligible], atol=tol, rtol=0)


def test_matrix_uses_phase_a_only():
    source = ScenarioRegistry.build("UnbalancedSag", {"seed": 41}).build()
    assert source.v.shape == (50_000, 3)
    case = build_case("UnbalancedSag", 41)
    assert case.schema["observation"] == "phase_a"
    assert case.schema["sag_phases"] == ["B", "C"]
    np.testing.assert_array_equal(case.v[:, 0], source.v[:, 0])


def test_simulated_case7_uses_archived_clock_without_reference():
    case = build_case(REPLAY, 42, CASE7)
    assert case.schema["input_kind"] == "simulated"
    assert case.schema["reference_kind"] == "unavailable"
    assert (
        case.schema["sha256_lf"]
        == "504305c01e2facb09aa2db8311ea1eae378d7fba26a974fdf9e2dade7afeae2c"
    )
    assert "csv_path" not in case.schema
    assert case.seed == 42
    assert case.fs_hz == 150_000 and case.f_nom_hz == 50
    assert case.schema["duration_s"] == 4
    assert case.schema["reference_version"] is None
    assert case.v.shape == (600_001, 1)
    np.testing.assert_allclose(case.t, np.arange(600_001) / 150_000, atol=1e-14, rtol=0)
    assert case.sample_valid.all() and not case.reference_valid.any()
    for values in (case.f_true, case.phi, case.A, case.roco_f_true):
        assert values.shape == case.t.shape and np.isnan(values).all()
    # A spectral diagnostic is independent of both the nominal setting and truth.
    peak_bin = np.argmax(abs(np.fft.rfft(case.v[:150_000, 0])))
    assert peak_bin == 75


def test_fixture_preserves_offset_and_declared_provenance(tmp_path):
    path = tmp_path / "chamorro_case7_3ph.csv"
    path.write_text("t,va,vb\n1,1,2\n1.001,3,4\n1.002,5,6\n", encoding="utf-8")
    fixture = build_case(REPLAY, 7, path, playback_kind="fixture")
    assert fixture.schema["input_kind"] == "fixture"
    assert fixture.fs_hz == pytest.approx(1000)
    np.testing.assert_array_equal(fixture.t, [1, 1.001, 1.002])
    np.testing.assert_array_equal(fixture.v[:, 0], [1, 3, 5])
    assert not fixture.reference_valid.any()
    assert build_case(REPLAY, 7, path).schema["input_kind"] == "unknown"
    assert (
        build_case(REPLAY, 7, path, playback_kind="measured").schema["input_kind"]
        == "measured"
    )


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("0,1", "two rows"),
        ("0,1\n0,2", "strictly increasing"),
        ("0,1\n0.001,2\n0.003,1", "uniformly spaced"),
        ("0,1\n0.001,nan", "finite"),
        ("0,1\n0.001,text", "numeric"),
    ],
)
def test_reject_malformed_playback(tmp_path, rows, message):
    path = tmp_path / "input.csv"
    path.write_text(f"time,va\n{rows}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        build_case(REPLAY, 7, path)


def test_missing_playback_and_invalid_case():
    with pytest.raises(FileNotFoundError, match="playback CSV"):
        build_case(REPLAY, 7, CASE7.with_suffix(".missing"))
    with pytest.raises(KeyError, match="not registered"):
        build_case("missing", 7)
    with pytest.raises(ValueError, match="seed"):
        build_case("G1_E1_Pure_50Hz", -1)


def test_playback_requires_header(tmp_path):
    path = tmp_path / "input.csv"
    path.write_text("0,1\n0.001,2\n0.002,3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        build_case(REPLAY, 7, path)
