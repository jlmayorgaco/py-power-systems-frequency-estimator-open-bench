"""
openfreqbench/scenarios/g2/e15_ibr_nightmare.py

IBR_Nightmare: Phase Jump (+60 deg) + 5th Harmonic + Inter-harmonic
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class IbrNightmareScenario(ScenarioBase):
    scenario_id: ClassVar[str] = "IBR_Nightmare"
    fs_hz: float = 10000.0
    duration_s: float = 5.0
    seed: int = 42
    tuning_map: ClassVar[dict[str, str]] = {"seed": "seed"}

    def build(self) -> ScenarioOutput:
        n = int(self.fs_hz * self.duration_s)
        t = np.arange(n, dtype=float) / self.fs_hz

        f_d = np.ones(n, dtype=float) * 60.0

        # ── Vectorized phase accumulation ─────────────────────────────────────
        # Original loop: phi[i] = i * (2π*60/fs), plus a one-time +π/3 offset
        # fired at the first sample where 0.6999 < t[i] < 0.7001 (i.e. i=7000
        # at fs=10 kHz).  All samples from that index onwards carry the offset.
        dphi = 2.0 * np.pi * 60.0 / self.fs_hz
        phase_accum = dphi * np.arange(n, dtype=float)
        jump_mask = (t > 0.6999) & (t < 0.7001)
        if jump_mask.any():
            jump_sample = int(np.argmax(jump_mask))
            phase_accum[jump_sample:] += np.pi / 3.0

        v_d = np.sin(phase_accum)
        v_d += 0.05 * np.sin(5 * phase_accum)
        v_d += 0.02 * np.sin(2 * math.pi * 32.5 * t)
        v_d += np.random.RandomState(self.seed).normal(0, 0.005, n)

        rocof = np.zeros_like(t)

        state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=60.0,
            seed=self.seed,
            f_true=f_d,
            phi=phase_accum,
            A=np.ones(n),
            v=v_d.reshape(-1, 1),
            roco_f_true=rocof,
            schema={"scenario_id": self.scenario_id, "seed": self.seed},
        )
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
