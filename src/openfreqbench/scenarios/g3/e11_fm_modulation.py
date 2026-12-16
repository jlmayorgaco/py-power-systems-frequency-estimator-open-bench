"""
openfreqbench/scenarios/g3/e11_fm_modulation.py

G3_E11_FM_Modulation — frequency-modulated 60 Hz signal.

Signal model:
    f(t)   = f_carrier + delta_f_hz * sin(2*pi*f_mod_hz*t)
    phi(t) = phi0 + 2*pi * integral_0^t f(tau) d_tau   [phase-continuous]
    v(t)   = A0 * sin(phi(t))

Default parameters: f_carrier = 60 Hz, delta_f_hz = 0.5 Hz, f_mod_hz = 2 Hz.

The instantaneous frequency oscillates sinusoidally between 59.5 and 60.5 Hz
at 2 Hz, representing inter-area power oscillations or governor-induced
frequency swings.  This is the canonical dynamic frequency tracking test.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G3_E11_FM_Modulation(ScenarioBase):
    """
    Frequency-modulated signal: f(t) = f_carrier + delta_f_hz·sin(2π·f_mod_hz·t).

    delta_f_hz = 0.5 Hz and f_mod_hz = 2 Hz produce a sinusoidal frequency
    oscillation representative of inter-area power swings.  The ground-truth
    instantaneous frequency is analytically known, enabling exact RMSE
    calculation. Phase follows the exact integral of the sinusoidal modulation.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    f_carrier: float = 60.0
    delta_f_hz: float = 0.5
    f_mod_hz: float = 2.0
    A0: float = 1.0
    phi0_rad: float = 0.0
    scenario_id: ClassVar[str] = "G3_E11_FM_Modulation"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "delta_f_hz": "delta_f_hz",
        "f_mod_hz": "f_mod_hz",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        n = max(2, round(self.T_s * fs))
        t = np.arange(n, dtype=float) / fs

        # Analytical instantaneous frequency
        f_true = float(self.f_carrier) + float(self.delta_f_hz) * np.sin(
            2.0 * np.pi * float(self.f_mod_hz) * t,
        )

        # Analytical ROCOF: d/dt f(t) = delta_f * 2π * f_mod * cos(2π * f_mod * t)
        roco_f_true = (
            float(self.delta_f_hz)
            * 2.0
            * np.pi
            * float(self.f_mod_hz)
            * np.cos(2.0 * np.pi * float(self.f_mod_hz) * t)
        )

        phi = self.phi0_rad + 2 * np.pi * self.f_carrier * t
        if self.f_mod_hz:
            phi += (
                2
                * self.delta_f_hz
                / self.f_mod_hz
                * np.sin(np.pi * self.f_mod_hz * t) ** 2
            )
        A = np.full(n, float(self.A0))
        v = (A * np.sin(phi)).reshape(-1, 1)

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f_carrier),
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v,
            roco_f_true=roco_f_true,
            schema={
                "scenario_id": self.scenario_id,
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "f_carrier": float(self.f_carrier),
                "delta_f_hz": float(self.delta_f_hz),
                "f_mod_hz": float(self.f_mod_hz),
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "modifiers": [],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
