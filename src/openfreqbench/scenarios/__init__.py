"""Benchmark scenarios."""

from openfreqbench.scenarios._base import (
    ScenarioBase,
    ScenarioModifiersMixin,
    ScenarioOutput,
    ScenarioState,
)
from openfreqbench.scenarios.g1.e2_pure_60hz import G1_E2_Pure_60Hz
from openfreqbench.scenarios.g1.e3_gaussian_noise import (
    G1_E3_Gaussian_Noise as G1_E2_Gaussian_Noise,
)
from openfreqbench.scenarios.g1.e4_gaussian_noise_sweep import (
    G1_E4_Gaussian_Noise_Sweep as G1_E2_Gaussian_Noise_Sweep,
)

__all__ = [
    "G1_E2_Gaussian_Noise",
    "G1_E2_Gaussian_Noise_Sweep",
    "G1_E2_Pure_60Hz",
    "ScenarioBase",
    "ScenarioModifiersMixin",
    "ScenarioOutput",
    "ScenarioState",
]
