"""
openfreqbench/scenarios/g1/e2_gaussian_noise_sweep.py

G1_E2_Gaussian_Noise_Sweep — pure 60 Hz sine with linearly sweeping Gaussian additive noise.

Signal model:
    v(t) = A0 * sin(2*pi*f0*t) + n(t)

    where n(t) = sigma(t) * e(t), with e(t) ~ N(0, 1) i.i.d.
    sigma(t) sweeps linearly from noise_sigma_start to noise_sigma_end over t in [0, T_s].

Frequency truth is constant at f0 = 60 Hz throughout.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.timebase import check_seed, make_time


@dataclass
class G1_E4_Gaussian_Noise_Sweep(ScenarioBase):
    """
    Pure 60 Hz sine corrupted by additive white Gaussian noise whose amplitude
    grows linearly over the duration of the scenario.

    Default sweeps from 0% (sigma=0.0) to 20% (sigma=0.20) of unit amplitude.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    f_nom_hz: float = 60.0
    A0: float = 1.0
    phi0_rad: float = 0.0
    seed: int = 42
    noise_sigma_start: float = 0.0
    noise_sigma_end: float = 0.20

    scenario_id: ClassVar[str] = "G1_E2_Gaussian_Noise_Sweep"
    scenario_base_id: ClassVar[str] = "G1_E2_Gaussian_Noise_Sweep"

    tuning_map: ClassVar[dict[str, str]] = {
        "f": "f_nom_hz",
        "freq": "f_nom_hz",
        "Vmax": "A0",
        "phi": "phi0_rad",
        "seed": "seed",
        "noise_sigma_start": "noise_sigma_start",
        "noise_sigma_end": "noise_sigma_end",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        check_seed(self.seed)
        t = make_time(fs, self.T_s, max_hz=self.f_nom_hz)
        if not all(
            np.isfinite(s) and s >= 0
            for s in (self.noise_sigma_start, self.noise_sigma_end)
        ):
            raise ValueError(
                "noise_sigma_start and noise_sigma_end must be finite and nonnegative",
            )
        n = t.size

        # True signal parameters
        f_true = np.full(n, float(self.f_nom_hz))
        phi = float(self.phi0_rad) + 2.0 * np.pi * float(self.f_nom_hz) * t
        A = np.full(n, float(self.A0))

        # Generate pure signal
        v_pure = A * np.sin(phi)

        # Generate sweeping standard deviation profile
        # t / self.T_s goes from 0.0 to (almost) 1.0
        sigma_t = float(self.noise_sigma_start) + (t / float(self.T_s)) * (
            float(self.noise_sigma_end) - float(self.noise_sigma_start)
        )

        # Generate baseline standard normal noise e(t) ~ N(0, 1)
        rng = np.random.default_rng(int(self.seed))
        base_noise = rng.standard_normal(size=n)

        # Scale noise point-by-point
        noise = base_noise * sigma_t

        # Combined signal
        v = (v_pure + noise).reshape(-1, 1)

        # Dynamically generate a traceable ID (e.g., G1_E2_Gaussian_Noise_Sweep_0_to_20pct)
        start_pct_label = f"{self.noise_sigma_start * 100:g}".replace(".", "_")
        end_pct_label = f"{self.noise_sigma_end * 100:g}".replace(".", "_")

        dynamic_id = f"{self.scenario_base_id}_{start_pct_label}_to_{end_pct_label}pct"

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
                "seed": int(self.seed),
                "fs_hz": fs,
                "f_nom_hz": float(self.f_nom_hz),
                "T_s": float(self.T_s),
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "noise_sigma_start": float(self.noise_sigma_start),
                "noise_sigma_end": float(self.noise_sigma_end),
                "modifiers": [
                    {
                        "type": "awgn_sweep",
                        "sigma_start": float(self.noise_sigma_start),
                        "sigma_end": float(self.noise_sigma_end),
                    },
                ],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=dynamic_id, state=state)
