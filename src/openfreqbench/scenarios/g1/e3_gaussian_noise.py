"""
openfreqbench/scenarios/g1/e2_gaussian_noise.py

G1_E2_Gaussian_Noise — pure 60 Hz sine with configurable Gaussian additive noise.

Signal model:
    v(t) = A0 * sin(2*pi*f0*t) + n(t)

    where n(t) ~ N(0, noise_sigma^2) i.i.d.

Frequency truth is constant at f0 = 60 Hz throughout.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.timebase import check_seed, make_time


@dataclass
class G1_E3_Gaussian_Noise(ScenarioBase):
    """
    Pure 60 Hz sine corrupted by additive white Gaussian noise at a configurable amplitude.
    Default noise_sigma is 0.01 (1% of unit amplitude).
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    f_nom_hz: float = 60.0
    A0: float = 1.0
    phi0_rad: float = 0.0
    seed: int = 42
    noise_sigma: float = 0.01  # Now a fully parameterized input

    scenario_id: ClassVar[str] = "G1_E2_Gaussian_Noise"
    scenario_base_id: ClassVar[str] = "G1_E2_Gaussian_Noise"
    schema_version: ClassVar[str] = "1.0.0"

    tuning_map: ClassVar[dict[str, str]] = {
        "f": "f_nom_hz",
        "freq": "f_nom_hz",
        "Vmax": "A0",
        "phi": "phi0_rad",
        "seed": "seed",
        "noise_sigma": "noise_sigma",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        check_seed(self.seed)
        t = make_time(fs, self.T_s, max_hz=self.f_nom_hz)
        if not np.isfinite(self.noise_sigma) or self.noise_sigma < 0:
            raise ValueError("noise_sigma must be finite and nonnegative")
        n = t.size

        # True signal parameters
        f_true = np.full(n, float(self.f_nom_hz))
        phi = float(self.phi0_rad) + 2.0 * np.pi * float(self.f_nom_hz) * t
        A = np.full(n, float(self.A0))

        # Generate pure signal
        v_pure = A * np.sin(phi)

        # Generate additive white Gaussian noise
        rng = np.random.default_rng(int(self.seed))
        noise = rng.normal(loc=0.0, scale=float(self.noise_sigma), size=n)

        # Combined signal
        v = (v_pure + noise).reshape(-1, 1)

        # Dynamically generate a traceable ID based on the noise input (e.g., G1_E2_Gaussian_Noise_5pct)
        pct_label = f"{self.noise_sigma * 100:g}".replace(".", "_")
        dynamic_id = f"{self.scenario_base_id}_{pct_label}pct"

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f_nom_hz),
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v,
            roco_f_true=np.zeros(n, dtype=float),
            schema={
                "scenario_id": dynamic_id,
                "schema_version": self.schema_version,
                "seed": int(self.seed),
                "fs_hz": fs,
                "f_nom_hz": float(self.f_nom_hz),
                "T_s": float(self.T_s),
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "noise_sigma": float(self.noise_sigma),
                "modifiers": [{"type": "awgn", "sigma": float(self.noise_sigma)}],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=dynamic_id, state=state)
