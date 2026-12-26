"""Contract and CPython smoke tests for the registry Pyodide bundle."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
import pytest

from openfreqbench.scenarios.matrix import build_case

ROOT = Path(__file__).resolve().parents[1]


def _runtime():
    path = ROOT / "web/panel/registry_runtime.py"
    spec = importlib.util.spec_from_file_location("registry_runtime", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_catalog_and_synthetic_case_smoke() -> None:
    runtime = _runtime()
    catalog = json.loads(runtime.catalog())
    assert catalog["diagnostic"] is True
    assert len(catalog["methods"]) == 40
    assert len(catalog["scenarios"]) == 28
    assert catalog["schema"] == "registry-wasm-239-v1"
    assert len(catalog["availability"]) == 28
    assert all(len(methods) == 40 for methods in catalog["availability"].values())
    assert catalog["unsupported"]["PI_GRU"]
    assert catalog["unsupported"]["G4_E18_Chamorro_Event"]

    result = json.loads(
        runtime.run("G1_E1_1_Pure_60Hz", 0, ["Baseline_Passthrough", "ZeroCrossing"]),
    )
    assert result["seed"] == 40124
    assert result["methods"] == ["Baseline_Passthrough", "ZeroCrossing"]
    assert result["samples"] == 8001
    assert result["common_samples"] > 0
    assert [row["status"] for row in result["results"]] == ["scored", "scored"]
    assert result["results"][0]["common_rmse_hz"] == 0.0

    mixed = json.loads(runtime.run("G1_E1_1_Pure_60Hz", 0, ["ZeroCrossing", "PI_GRU"]))
    assert mixed["results"][0]["rmse_hz"] is not None
    assert mixed["common_samples"] == 0
    assert mixed["results"][0]["common_rmse_hz"] is None


def test_registry_zip_is_deterministic_and_excludes_playback(tmp_path: Path) -> None:
    from scripts.pack_registry import build

    first = build(tmp_path / "first.zip")
    second = build(tmp_path / "second.zip")
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        names = set(archive.namelist())
        assert "registry_runtime.py" in names
        assert "catalog.json" in names
        assert "LICENSE" in names
        assert "openfreqbench/estimators/registry.py" in names
        assert "openfreqbench/scenarios/matrix.py" in names
        assert not any("chamorro_case7_3ph.csv" in name for name in names)
        catalog = json.loads(archive.read("catalog.json"))
        assert len(catalog["methods"]) == 40
        assert len(catalog["scenarios"]) == 28
        assert catalog["diagnostic"] is True


def test_case7_requires_approved_local_bytes_and_is_observational(
    tmp_path: Path,
) -> None:
    runtime = _runtime()
    rejected = tmp_path / "not-case7.csv"
    rejected.write_text("time,voltage\n0,1\n", encoding="utf-8")
    try:
        runtime.run("G4_E18_Chamorro_Event", 0, ["ZeroCrossing"], str(rejected))
    except ValueError as exc:
        assert "unapproved Case 7" in str(exc)
    else:
        raise AssertionError("arbitrary playback CSV was accepted")

    source = ROOT / "legacy_sgsma/chamorro_case7_3ph.csv"
    observed = json.loads(
        runtime.run(
            "G4_E18_Chamorro_Event",
            0,
            ["Baseline_Passthrough", "ZeroCrossing"],
            str(source),
        ),
    )
    assert observed["seed"] == 40124
    assert observed["samples"] == 39001
    assert observed["reference_kind"] == "unavailable"
    assert observed["input_sha256"]
    assert observed["common_samples"] == 0
    assert all(row["status"] == "observed" for row in observed["results"])
    assert all(row["rmse_hz"] is None for row in observed["results"])
    assert observed["results"][0]["valid_samples"] == 39001

    signal = pytest.importorskip("scipy.signal")
    raw = build_case("G4_E18_Chamorro_Event", 40124, source)
    factor = 15
    expected_taps = signal.firwin(20 * factor + 1, 1 / factor, window=("kaiser", 5.0))
    filtered = signal.lfilter(expected_taps, [1.0], raw.v[:, 0])[::factor]
    times = raw.t[::factor]
    scale = np.sqrt(2.0 * np.mean(filtered[:1000] ** 2))
    expected_voltage = filtered[1000:] / scale
    from web.panel.registry_runtime import _case7_observations

    actual_times, actual_voltage = _case7_observations(str(source), 40124)
    np.testing.assert_array_equal(actual_times, times[1000:])
    np.testing.assert_allclose(actual_voltage, expected_voltage, rtol=2e-14, atol=2e-14)
