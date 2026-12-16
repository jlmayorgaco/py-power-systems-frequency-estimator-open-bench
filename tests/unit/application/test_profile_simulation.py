"""Profile simulations preserve measured versus synthetic TTE provenance."""

import json

import pytest

from openfreqbench.application.clock_simulation import ClockSimulationConfig
from openfreqbench.application.compute_model import ComputeModelConfig
from openfreqbench.application.profile_simulation import simulate_with_profile
from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.profiling.complexity import fit_complexity


def _profile(source: str = "measured"):
    return fit_complexity(
        [1, 2, 3],
        [10_000, 20_000, 30_000],
        estimator="estimator-a",
        source=source,
    )


def test_profile_tte_drives_simulation_and_run_manifest(tmp_path) -> None:
    path = tmp_path / "run.json"
    result = simulate_with_profile(
        [PMU_Input(0, (1, 2)), PMU_Input(0.01, (3, 4))],
        lambda frame: None,
        _profile(),
        config=ClockSimulationConfig(sample_period_ns=10_000_000),
        factor=2,
        run_json=path,
    )
    assert [item.synthetic_tte_ns for item in result.profiled_tte] == [40_000, 40_000]
    assert [row.measured_tte_ns for row in result.clock_result.rows] == [40_000, 40_000]
    manifest = json.loads(path.read_text(encoding="utf8"))
    assert manifest["cost_source"] == "synthetic"
    assert manifest["profile_source"] == "measured"
    assert manifest["profile_factor"] == 2
    assert manifest["compute_model"]["compute_model_enabled"] is False


def test_profile_simulation_rejects_ambiguous_or_double_modeled_cost() -> None:
    frame = [PMU_Input(0, (1, 2))]
    with pytest.raises(ValueError, match="measured source"):
        simulate_with_profile(
            frame,
            lambda value: None,
            _profile("synthetic"),
            config=ClockSimulationConfig(sample_period_ns=1),
        )
    with pytest.raises(ValueError, match="cannot be combined"):
        simulate_with_profile(
            frame,
            lambda value: None,
            _profile(),
            config=ClockSimulationConfig(
                sample_period_ns=1,
                compute_model_enabled=True,
                compute_model=ComputeModelConfig(),
            ),
        )
