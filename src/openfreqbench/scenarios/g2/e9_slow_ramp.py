"""
openfreqbench/scenarios/g2/e9_slow_ramp.py

G2_E9_Slow_Ramp_minus0p5Hzs — slow frequency ramp at -0.5 Hz/s.

Signal model:
    f(t) = f_start                                      for t < t_ramp_start
           f_start + rocof_hz_s * (t - t_ramp_start)    for t_ramp_start <= t < t_ramp_end
           f_start + rocof_hz_s * (t_ramp_end - t_ramp_start)  for t >= t_ramp_end

    phi(t) = phi0 + 2*pi * integral_0^t f(tau) d_tau   [phase-continuous]
    v(t)   = A0 * sin(phi(t))

RoCoF = -0.5 Hz/s is representative of a slow frequency decline typical of
primary frequency response following a minor generation deficit.  The long
ramp window (0.5 s to 3.5 s) ensures estimators must track a smoothly
varying frequency over an extended interval.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.envelopes import linear_ramp


@dataclass
class G2_E9_Slow_Ramp_minus0p5Hzs(ScenarioBase):
    """
    Frequency ramp at -0.5 Hz/s from t_ramp_start to t_ramp_end, held flat
    at the final frequency thereafter.

    rocof_hz_s = -0.5 Hz/s represents a slow, benign frequency decline within
    normal grid operation.  The extended ramp period tests estimator dynamic
    tracking bias under gradual frequency evolution.  Phase continuity is
    maintained throughout the record.
    """

    fs_hz: float = 10_000.0
    T_s: float = 5.0
    seed: int = 42
    f_start: float = 60.0
    rocof_hz_s: float = -0.5
    t_ramp_start: float = 0.5
    t_ramp_end: float = 3.5
    A0: float = 1.0
    phi0_rad: float = 0.0
    scenario_id: ClassVar[str] = "G2_E9_Slow_Ramp_minus0p5Hzs"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        n = max(2, round(self.T_s * fs))
        t = np.arange(n, dtype=float) / fs

        f_end = float(self.f_start) + float(self.rocof_hz_s) * (
            self.t_ramp_end - self.t_ramp_start
        )
        f_true, phi, roco_f_true = linear_ramp(
            t,
            self.t_ramp_start,
            self.t_ramp_end,
            self.f_start,
            self.rocof_hz_s,
            self.phi0_rad,
        )
        A = np.full(n, float(self.A0))
        v = (A * np.sin(phi)).reshape(-1, 1)

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f_start),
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
                "f_start": float(self.f_start),
                "f_end": f_end,
                "rocof_hz_s": float(self.rocof_hz_s),
                "t_ramp_start": float(self.t_ramp_start),
                "t_ramp_end": float(self.t_ramp_end),
                "event_times_s": [self.t_ramp_start, self.t_ramp_end],
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "modifiers": [],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
