"""
openfreqbench/scenarios/g3/e12_phase_jump.py

G3_E12_Phase_Jump — instantaneous phase discontinuity at t_jump.

Signal model:
    phi(t) = 2*pi*f_nom*t                   for t < t_jump
             2*pi*f_nom*t + jump_rad          for t >= t_jump

    v(t)   = A0 * sin(phi(t))

The true instantaneous frequency is constant at f_nom = 60 Hz throughout;
only the absolute phase shifts by jump_rad at t_jump.

Default: jump_rad = π/6 ≈ 0.5236 rad (30°).

Phase jumps arise from tap-changer operations, capacitor switching, and
fault clearance.  Estimators that track phase via wrapped integration will
exhibit a transient frequency spike of finite duration at the jump instant.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.timebase import check_seed, make_time


@dataclass
class G3_E12_Phase_Jump(ScenarioBase):
    """
    Instantaneous phase jump of jump_rad at t_jump seconds.

    True frequency remains constant at f_nom = 60 Hz.  The phase
    discontinuity (default 30° = π/6 rad) is introduced by directly
    offsetting the accumulated phase angle at t_jump.  Tests estimator
    handling of sudden phase changes without true frequency deviation.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    f_nom: float = 60.0
    t_jump: float = 0.5
    jump_rad: float = 0.5236  # pi/6 ≈ 30 degrees
    A0: float = 1.0
    phi0_rad: float = 0.0
    scenario_id: ClassVar[str] = "G3_E12_Phase_Jump"
    schema_version: ClassVar[str] = "1.0.0"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "t_jump": "t_jump",
        "jump_rad": "jump_rad",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        check_seed(self.seed)
        t = make_time(fs, self.T_s, max_hz=self.f_nom)
        if not 0 < self.t_jump <= t[-1]:
            raise ValueError("t_jump must leave samples before and after the jump")
        if not np.isfinite(self.jump_rad):
            raise ValueError("jump_rad must be finite")
        n = t.size

        f_true = np.full(n, float(self.f_nom))

        # Phase-continuous integration with a phase offset at t_jump
        dphi = 2.0 * np.pi * float(self.f_nom) / fs
        phi = float(self.phi0_rad) + dphi * np.arange(n, dtype=float)
        phi[t >= self.t_jump] += float(self.jump_rad)

        A = np.full(n, float(self.A0))
        v = (A * np.sin(phi)).reshape(-1, 1)

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f_nom),
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v,
            roco_f_true=np.zeros(n, dtype=float),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": self.schema_version,
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "f_nom": float(self.f_nom),
                "t_jump": float(self.t_jump),
                "event_times_s": [self.t_jump],
                "jump_rad": float(self.jump_rad),
                "jump_deg": float(self.jump_rad) * 180.0 / np.pi,
                "frequency_reference_hz": float(self.f_nom),
                "phase_jump_convention": "right-continuous phase offset; no sustained frequency change",
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "modifiers": [{"type": "phase_jump", "jump_rad": float(self.jump_rad)}],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
