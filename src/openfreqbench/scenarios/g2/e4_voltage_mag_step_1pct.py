"""
openfreqbench/scenarios/g2/e4_voltage_mag_step_1pct.py

G2_E4_Voltage_Mag_Step_1pct — abrupt 1% voltage magnitude step.

Signal model:
    A(t) = 1.0           for t < t_step
           1.0 + delta_pu  for t >= t_step   (delta_pu = 0.01)

    phi(t) = 2*pi*60*t   (constant frequency, phase-continuous)
    v(t)   = A(t) * sin(phi(t))

True frequency is constant at 60 Hz throughout; only amplitude changes.
This scenario tests estimator immunity to abrupt amplitude disturbances.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G2_E4_Voltage_Mag_Step_1pct(ScenarioBase):
    """
    Pure 60 Hz sine with an abrupt 1% voltage magnitude step at t_step seconds.

    Amplitude transitions from 1.0 pu to 1.01 pu (delta_pu = 0.01) at t_step = 0.5 s.
    Frequency truth remains constant at 60 Hz.  Tests estimator sensitivity to
    amplitude disturbances that should not affect frequency estimates.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    t_step: float = 0.5
    delta_pu: float = 0.01
    scenario_id: ClassVar[str] = "G2_E4_Voltage_Mag_Step_1pct"
    schema_version: ClassVar[str] = "1.0.0"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "t_step": "t_step",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        if fs <= 0 or self.T_s <= 0 or not 0 < self.t_step < self.T_s:
            raise ValueError("Require positive sampling/duration and an interior step")
        if self.delta_pu <= -1:
            raise ValueError("delta_pu must keep post-step magnitude positive")
        n = max(2, round(float(self.T_s) * fs))
        t = np.arange(n, dtype=float) / fs
        phi = 2.0 * np.pi * 60.0 * t
        A = np.where(t >= self.t_step, 1.0 + self.delta_pu, 1.0)
        f_true = np.full(n, 60.0)
        v = (A * np.sin(phi)).reshape(-1, 1)
        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=60.0,
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v,
            roco_f_true=np.zeros(n),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": self.schema_version,
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "f_nom_hz": 60.0,
                "A_pre_pu": 1.0,
                "delta_pu": float(self.delta_pu),
                "t_step_s": float(self.t_step),
                "modifiers": [
                    {"type": "magnitude_step", "delta_pu": float(self.delta_pu)},
                ],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
