"""
openfreqbench/scenarios/g4/e16_composite_islanding.py

G4_E16_Composite_Islanding — composite islanding event with simultaneous voltage sag
and frequency ramp.

Signal model (both effects start simultaneously at t_event):
    A(t) = 1.0                                       for t < t_event
           1.0 - v_sag_pu                             for t >= t_event

    f(t) = 60.0                                      for t < t_event
           60.0 + rocof_hz_s * (t - t_event)         for t >= t_event

    phi(t) = phi0 + 2*pi * integral_0^t f(tau) d_tau   [phase-continuous]
    v(t)   = A(t) * sin(phi(t))

Default: t_event = 0.5 s, v_sag_pu = 0.10 (-10% voltage), rocof_hz_s = 2 Hz/s.

This scenario reproduces the first instants of an islanding event where the
distributed resource loses mains synchronism.  The simultaneous onset of
voltage sag and frequency ramp is the key diagnostic signature targeted by
islanding detection algorithms.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.timebase import check_seed, make_time


@dataclass
class G4_E16_Composite_Islanding(ScenarioBase):
    """
    Composite islanding event: voltage sag (-v_sag_pu) and frequency ramp
    (+rocof_hz_s Hz/s) start simultaneously at t_event seconds.

    The co-occurrence of amplitude drop and accelerating frequency deviation
    is the canonical signature of an islanding event in IEEE 1547 and
    IEC 62116 test suites.  Tests whether estimators remain unambiguous
    under combined amplitude-and-frequency disturbance.
    """

    fs_hz: float = 10_000.0
    T_s: float = 3.0
    seed: int = 42
    t_event: float = 0.5
    v_sag_pu: float = 0.10
    rocof_hz_s: float = 2.0
    scenario_id: ClassVar[str] = "G4_E16_Composite_Islanding"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "t_event": "t_event",
    }

    def build(self) -> ScenarioOutput:
        check_seed(self.seed)
        t = make_time(self.fs_hz, self.T_s, max_hz=60.0)
        if not 0 < self.t_event <= t[-1]:
            raise ValueError("t_event must leave samples before and after islanding")
        if not 0 <= self.v_sag_pu < 1:
            raise ValueError("v_sag_pu must be a fractional drop in [0, 1)")
        if not 0 < 60 + self.rocof_hz_s * (self.T_s - self.t_event) < self.fs_hz / 2:
            raise ValueError(
                "rocof_hz_s must keep frequency positive and below Nyquist",
            )

        active = t >= self.t_event
        elapsed = np.maximum(t - self.t_event, 0.0)
        envelope = np.where(active, 1.0 - self.v_sag_pu, 1.0)
        phi = 2 * np.pi * (60 * t + 0.5 * self.rocof_hz_s * elapsed**2)
        self.state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=60.0,
            seed=self.seed,
            f_true=60 + self.rocof_hz_s * elapsed,
            phi=phi,
            A=envelope,
            v=(envelope * np.sin(phi))[:, None],
            roco_f_true=np.where(active, self.rocof_hz_s, 0.0),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": "1.0.0",
                "seed": self.seed,
                "fs_hz": self.fs_hz,
                "T_s": self.T_s,
                "f_nom_hz": 60.0,
                "event_s": self.t_event,
                "event_times_s": [self.t_event],
                "v_sag_pu": self.v_sag_pu,
                "rocof_hz_s": self.rocof_hz_s,
                "modifiers": [{"type": "sag"}, {"type": "frequency_ramp"}],
            },
        )
        return ScenarioOutput(self.scenario_id, self.state)
