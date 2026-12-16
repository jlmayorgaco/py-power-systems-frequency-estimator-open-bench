"""
openfreqbench/scenarios/g2/e6_freq_step_59p5.py

G2_E6_Freq_Step_60_to_59p5 — abrupt frequency step from 60.0 to 59.5 Hz.

Signal model:
    f(t) = f_before      for t < t_step
           f_after        for t >= t_step   (f_before=60.0, f_after=59.5)

    phi(t) = phi0 + 2*pi * integral_0^t f(tau) d_tau   [phase-continuous]
    v(t)   = A0 * sin(phi(t))

The phase integral is computed exactly to guarantee phase continuity across
the step — no artificial phase discontinuity is introduced.

This -0.5 Hz step represents a mild under-frequency event, typical of a
small generator trip on a well-interconnected grid.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G2_E6_Freq_Step_60_to_59p5(ScenarioBase):
    """
    Phase-continuous frequency step from 60.0 Hz to 59.5 Hz at t_step seconds.

    The -0.5 Hz step (delta_f = -0.5 Hz) represents a mild under-frequency
    disturbance.  Phase continuity is preserved across the step instant.
    Tests estimator transient response to small frequency deviations.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    t_step: float = 0.5
    f_before: float = 60.0
    f_after: float = 59.5
    A0: float = 1.0
    phi0_rad: float = 0.0
    scenario_id: ClassVar[str] = "G2_E6_Freq_Step_60_to_59p5"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "t_step": "t_step",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        n = max(2, round(self.T_s * fs))
        t = np.arange(n, dtype=float) / fs

        step_sample = max(1, min(round(self.t_step * fs), n - 1))

        f_true = np.empty(n, dtype=float)
        f_true[:step_sample] = float(self.f_before)
        f_true[step_sample:] = float(self.f_after)

        dphi = 2.0 * np.pi * f_true / fs
        phi = float(self.phi0_rad) + np.concatenate([[0.0], np.cumsum(dphi[:-1])])
        A = np.full(n, float(self.A0))
        v = (A * np.sin(phi)).reshape(-1, 1)

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f_before),
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v,
            roco_f_true=np.zeros(n, dtype=float),
            schema={
                "scenario_id": self.scenario_id,
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "t_step": float(self.t_step),
                "event_times_s": [step_sample / fs],
                "f_before": float(self.f_before),
                "f_after": float(self.f_after),
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "delta_f_hz": float(self.f_after) - float(self.f_before),
                "modifiers": [],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
