"""
openfreqbench/scenarios/g4/e19_ibr_multievent.py

IBR MultiEvent: Composite Scenario (Phase Jumps, Fast ROCOF, Ring-down)
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class IbrMultiEventScenario(ScenarioBase):
    scenario_id: ClassVar[str] = "IBR_MultiEvent"
    fs_hz: float = 10000.0
    duration_s: float = 5.0
    seed: int = 42
    tuning_map: ClassVar[dict[str, str]] = {"seed": "seed"}

    def build(self) -> ScenarioOutput:
        n = int(self.fs_hz * self.duration_s)
        t = np.arange(n) / self.fs_hz

        f_e = np.ones(n) * 60.0

        seg3 = (t >= 1.2) & (t < 2.5)
        seg4 = (t >= 2.5) & (t < 3.5)
        seg5 = t >= 3.5

        f_e[seg3] = 60.0 - 6.0 * (t[seg3] - 1.2)

        tau = t[seg4] - 2.5
        f_e[seg4] = 60.0 + 2.0 * np.exp(-3.0 * tau) * np.sin(2.0 * math.pi * 3.0 * tau)

        # Integrate each frequency deviation over its physical support. Once
        # it ends, retain the accumulated phase without extending the deviation.
        ramp_s = np.clip(t - 1.2, 0.0, 1.3)
        ring_s = np.clip(t - 2.5, 0.0, 1.0)
        omega = 2.0 * math.pi * 3.0
        decay = -3.0 + 1j * omega
        ring_cycles = 2.0 * np.imag(np.expm1(decay * ring_s) / decay)
        phi_e = 2.0 * math.pi * (60.0 * t - 3.0 * ramp_s**2 + ring_cycles)
        phi_e[t >= 1.0] += math.radians(40.0)
        phi_e[t >= 2.5] += math.radians(80.0)

        amp_e = np.ones(n)
        amp_e[seg3] = 1.0 - 0.15 * (t[seg3] - 1.2) / (2.5 - 1.2)
        amp_e[seg4] = 0.85 + 0.2 * np.exp(-3.0 * tau) * np.cos(
            2.0 * math.pi * 3.0 * tau,
        )
        amp_e[seg5] = 1.05

        v_base = amp_e * np.sin(phi_e)
        v_base += 0.05 * np.sin(5 * phi_e)
        v_base += 0.03 * np.sin(7 * phi_e)

        rng = np.random.RandomState(self.seed)
        v_e = v_base + rng.normal(0, 0.003, n)
        impulse_mask = rng.rand(n) < 5e-4
        v_e += impulse_mask * rng.normal(0, 0.05, n)

        rocof = np.zeros_like(t)
        rocof[seg3] = -6.0
        rocof[seg4] = (
            2.0
            * np.exp(-3.0 * tau)
            * (omega * np.cos(omega * tau) - 3.0 * np.sin(omega * tau))
        )

        state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=60.0,
            seed=self.seed,
            f_true=f_e,
            phi=phi_e,
            A=amp_e,
            v=v_e.reshape(-1, 1),
            roco_f_true=rocof,
            schema={
                "scenario_id": self.scenario_id,
                "seed": self.seed,
                "event_times_s": [1.0, 1.2, 2.5, 3.5],
            },
        )
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
