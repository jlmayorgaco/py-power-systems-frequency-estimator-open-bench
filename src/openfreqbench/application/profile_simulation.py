"""Clock simulation using synthetic TTE derived from an explicit measured fit."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from openfreqbench.application.clock_simulation import (
    ClockSimulationConfig,
    ClockSimulationResult,
    simulate_dual_clock,
)
from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.profiling.complexity import ComplexityFit
from openfreqbench.profiling.complexity_emulation import (
    ProfiledRuntime,
    apply_runtime_profile,
)
from openfreqbench.profiling.run_manifest import write_run_json


@dataclass(frozen=True)
class ProfileSimulationResult:
    clock_result: ClockSimulationResult
    profile: ComplexityFit
    factor: float
    profiled_tte: tuple[ProfiledRuntime, ...]
    cost_source: str = "synthetic"

    def metadata(self) -> dict[str, object]:
        return {
            "cost_source": self.cost_source,
            "profile_source": self.profile.source,
            "profile": self.profile.as_dict(),
            "profile_factor": self.factor,
            "profiled_frame_count": len(self.profiled_tte),
            "profiled_tte": [asdict(item) for item in self.profiled_tte],
        }


def simulate_with_profile(
    frames: Iterable[PMU_Input],
    update: Callable[[PMU_Input], Any],
    profile: ComplexityFit,
    *,
    config: ClockSimulationConfig,
    factor: float = 1.0,
    input_size: Callable[[PMU_Input, int], int] | None = None,
    run_json: Path | None = None,
) -> ProfileSimulationResult:
    """Run the dual-clock harness with a synthetic per-frame profile TTE.

    Profile execution is virtual by default: no real sleeping occurs. A JSON
    manifest explicitly labels the cost as synthetic and records the measured
    source fit, factor, and per-frame estimates. The compute-cost model must be
    disabled to avoid applying a second synthetic TTE transformation.
    """
    if profile.source != "measured":
        raise ValueError("profile emulation requires a measured source fit")
    if config.compute_model_enabled:
        raise ValueError(
            "profile emulation cannot be combined with compute_model_enabled",
        )
    frame_list = tuple(frames)
    estimates: list[ProfiledRuntime] = []

    def measured_for(frame: PMU_Input, index: int) -> int:
        size = (
            input_size(frame, index) if input_size is not None else len(frame.samples)
        )
        estimate = apply_runtime_profile(profile, size, factor=factor)
        if estimate is None:
            raise RuntimeError("profile emulation unexpectedly disabled")
        estimates.append(estimate)
        return estimate.synthetic_tte_ns

    clock_result = simulate_dual_clock(frame_list, update, measured_for, config=config)
    result = ProfileSimulationResult(clock_result, profile, factor, tuple(estimates))
    if run_json is not None:
        write_run_json(
            Path(run_json),
            {
                "schema": "ofb-profile-simulation-v1",
                **result.metadata(),
            },
            clock=clock_result,
        )
    return result
