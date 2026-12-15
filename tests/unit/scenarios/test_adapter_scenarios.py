"""
Unit tests for COMTRADE and OpenDSS adapter ScenarioState contracts.

OFB-005 / OFB-006: Both adapters previously omitted required ScenarioState
fields (seed, phi, A, schema), causing AttributeError / TypeError crashes.

These tests verify:
  - ScenarioState can be constructed with the exact field set the adapters now
    supply (no TypeError / missing-field crash).
  - All mandatory fields are present and have the correct dtype/shape.
  - Truth arrays are NaN (no-ground-truth mode).
  - build() raises ValueError when paths are missing (not AttributeError).
  - scenario_id is set on each class.
"""

from __future__ import annotations

import numpy as np
import pytest

from openfreqbench.scenarios._base import ScenarioState
from openfreqbench.scenarios.adapters.comtrade_scenario import COMTRADEScenario
from openfreqbench.scenarios.adapters.opendss_scenario import OpenDSSPlaybackScenario

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _make_playback_state(n: int = 100, fs: float = 1000.0) -> ScenarioState:
    """Construct a ScenarioState matching the no-ground-truth adapter pattern."""
    nan_arr = np.full(n, float("nan"))
    return ScenarioState(
        t=np.arange(n) / fs,
        fs_hz=fs,
        f_nom_hz=60.0,
        seed=0,
        f_true=nan_arr.copy(),
        phi=nan_arr.copy(),
        A=nan_arr.copy(),
        roco_f_true=nan_arr.copy(),
        v=np.zeros((n, 1)),
        schema={"scenario_id": "test", "source": "unit-test"},
    )


# ─────────────────────────────────────────────────────────────────────────────
# ScenarioState contract — no-ground-truth mode
# ─────────────────────────────────────────────────────────────────────────────


def test_playback_state_constructs_without_error():
    """The no-ground-truth field set must not raise TypeError."""
    state = _make_playback_state()
    assert state is not None


def test_playback_state_required_fields_present():
    state = _make_playback_state(n=50)
    for field in (
        "t",
        "fs_hz",
        "f_nom_hz",
        "seed",
        "f_true",
        "phi",
        "A",
        "v",
        "schema",
    ):
        assert hasattr(state, field), f"ScenarioState missing field: {field}"


def test_playback_state_truth_arrays_are_nan():
    state = _make_playback_state(n=80)
    assert np.all(np.isnan(state.f_true)), "f_true must be NaN for playback scenarios"
    assert np.all(np.isnan(state.phi)), "phi must be NaN for playback scenarios"
    assert np.all(np.isnan(state.A)), "A must be NaN for playback scenarios"
    assert np.all(np.isnan(state.roco_f_true)), "roco_f_true must be NaN for playback"


def test_playback_state_array_lengths_consistent():
    n = 120
    state = _make_playback_state(n=n)
    assert len(state.t) == n
    assert len(state.f_true) == n
    assert len(state.phi) == n
    assert len(state.A) == n
    assert state.v.shape == (n, 1)


def test_playback_state_seed_is_zero():
    state = _make_playback_state()
    assert state.seed == 0


def test_playback_state_schema_is_dict():
    state = _make_playback_state()
    assert isinstance(state.schema, dict)


# ─────────────────────────────────────────────────────────────────────────────
# COMTRADEScenario — class contract
# ─────────────────────────────────────────────────────────────────────────────


def test_comtrade_scenario_id():
    assert COMTRADEScenario.scenario_id == "COMTRADE_Playback"


def test_comtrade_instantiates():
    sc = COMTRADEScenario()
    assert sc is not None


def test_comtrade_build_raises_valueerror_on_missing_paths():
    """Empty paths must raise ValueError, not AttributeError or TypeError."""
    sc = COMTRADEScenario()
    with pytest.raises(ValueError, match="cfg_path"):
        sc.build()


def test_comtrade_build_raises_valueerror_not_attributeerror():
    """Regression: missing ScenarioState fields used to cause AttributeError."""
    sc = COMTRADEScenario(cfg_path="", dat_path="")
    with pytest.raises(ValueError):
        sc.build()


# ─────────────────────────────────────────────────────────────────────────────
# OpenDSSPlaybackScenario — class contract
# ─────────────────────────────────────────────────────────────────────────────


def test_opendss_scenario_id():
    assert OpenDSSPlaybackScenario.scenario_id == "OpenDSS_Playback"


def test_opendss_instantiates():
    sc = OpenDSSPlaybackScenario()
    assert sc is not None


def test_opendss_build_raises_valueerror_on_missing_path():
    """Empty csv_path must raise ValueError, not TypeError or AttributeError."""
    sc = OpenDSSPlaybackScenario()
    with pytest.raises(ValueError, match="csv_path"):
        sc.build()


def test_opendss_build_raises_valueerror_not_attributeerror():
    """Regression: missing ScenarioState fields used to cause AttributeError."""
    sc = OpenDSSPlaybackScenario(csv_path="")
    with pytest.raises(ValueError):
        sc.build()


# ─────────────────────────────────────────────────────────────────────────────
# OpenDSS build path — state construction with synthetic data
# ─────────────────────────────────────────────────────────────────────────────


def test_opendss_state_fields_fully_populated(tmp_path):
    """With a real CSV file the build() must return a fully populated state."""
    # Write a minimal CSV with header + 200 rows
    n = 200
    t = np.arange(n) / 1000.0
    v = np.sin(2 * np.pi * 60.0 * t)
    csv_file = tmp_path / "test_voltage.csv"
    header = "time,voltage"
    np.savetxt(
        csv_file,
        np.column_stack([t, v]),
        delimiter=",",
        header=header,
        comments="",
    )

    sc = OpenDSSPlaybackScenario(csv_path=str(csv_file), fs_hz=1000.0)
    out = sc.build()
    state = out.state

    # All mandatory fields must be present (no AttributeError / TypeError)
    for field in (
        "t",
        "fs_hz",
        "f_nom_hz",
        "seed",
        "f_true",
        "phi",
        "A",
        "v",
        "schema",
    ):
        assert hasattr(state, field), f"state missing field: {field}"

    assert len(state.t) == n
    assert len(state.f_true) == n
    assert np.all(np.isnan(state.f_true)), "f_true must be NaN (no ground truth)"
    assert np.all(np.isnan(state.phi)), "phi must be NaN (no ground truth)"
    assert np.all(np.isnan(state.A)), "A must be NaN (no ground truth)"
    assert state.seed == 0
    assert isinstance(state.schema, dict)
    assert state.schema.get("scenario_id") == "OpenDSS_Playback"
