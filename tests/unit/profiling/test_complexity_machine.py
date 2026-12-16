"""Machine profile normalization requires explicit compatible performance data."""

import json

import pytest

from openfreqbench.profiling.complexity_machine import (
    aggregate_machine_profiles,
    export_machine_profiles,
    normalize_tte_ns,
)


def test_profiles_export_aggregate_and_clock_normalization(tmp_path) -> None:
    fast = {
        "cpu": {"model": "CPU-A", "logical": 8, "physical": 4},
        "ram_bytes": 16_000,
        "cpu_clock_mhz": 2_000,
    }
    reference = {
        "cpu": {"model": "CPU-B", "logical": 4, "physical": 4},
        "ram_bytes": 8_000,
        "cpu_clock_mhz": 1_000,
    }
    path = tmp_path / "machines.json"
    export_machine_profiles(path, [fast, reference])
    assert json.loads(path.read_text(encoding="utf8"))[0]["cpu"]["model"] == "CPU-A"
    aggregate = aggregate_machine_profiles([fast, reference])
    assert aggregate["profile_count"] == 2
    assert aggregate["cpu_model_counts"] == {"CPU-A": 1, "CPU-B": 1}
    assert aggregate["logical_threads"]["median"] == 6

    normalized = normalize_tte_ns(2_000_000, fast, reference, basis="cpu_clock_mhz")
    reference_tte = 4_000_000
    assert normalized["normalized_tte_ns"] == pytest.approx(reference_tte, rel=0.1)
    assert normalized["source"] == "normalized_estimate"
    with pytest.raises(FileExistsError):
        export_machine_profiles(path, [fast])


def test_missing_or_invalid_machine_rate_is_not_guessed() -> None:
    with pytest.raises(ValueError, match="positive finite specint_score"):
        normalize_tte_ns(1, {"specint_score": 10}, {}, basis="specint_score")
    with pytest.raises(ValueError, match="positive finite cpu_clock_mhz"):
        normalize_tte_ns(
            1,
            {"cpu_clock_mhz": 0},
            {"cpu_clock_mhz": 2_000},
            basis="cpu_clock_mhz",
        )
