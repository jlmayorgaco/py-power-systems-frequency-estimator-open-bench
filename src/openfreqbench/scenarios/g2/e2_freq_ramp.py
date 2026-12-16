"""
openfreqbench/scenarios/g2/e2_freq_ramp.py

G2_E2_FreqRamp — pure sine with a linear frequency ramp.

Signal model:
    f(t) = f0_hz                              for t < onset_frac * T_s
           f0_hz + ramp_rate_hzs * (t - t0)  for t >= onset_frac * T_s
           limited to a deviation of abs(df_max_hz) in the ramp direction

    phi(t) = phi0 + 2*pi * integral_0^t f(tau) d_tau  [phase-continuous]
    v(t)   = A0 * sin(phi(t))

Phase follows the exact integral, including the constant tail after clipping.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.envelopes import linear_ramp


@dataclass
class G2_E2_FreqRamp(ScenarioBase):
    """
    60-Hz sine that begins a linear frequency ramp at onset_frac * T_s.

    Default: ramp starts at t=0.5s, rate=2 Hz/s, lasts until end.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0  # seconds; long enough to see ramp settling
    f0_hz: float = 60.0  # pre-ramp frequency
    ramp_rate_hzs: float = 2.0  # Hz/s — positive = ramp up
    onset_frac: float = 0.25  # fraction of T_s at which ramp begins
    df_max_hz: float = 10.0  # max total frequency deviation (clamp)
    A0: float = 1.0
    phi0_rad: float = 0.0
    seed: int = 0
    scenario_id: ClassVar[str] = "G2_E2_FreqRamp"

    tuning_map: ClassVar[dict[str, str]] = {
        "f0": "f0_hz",
        "ramp_rate": "ramp_rate_hzs",
        "onset_frac": "onset_frac",
        "Vmax": "A0",
        "phi": "phi0_rad",
        "seed": "seed",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        n = max(2, round(self.T_s * fs))
        t = np.arange(n, dtype=float) / fs

        # ── Frequency profile ────────────────────────────────────────────────
        onset_sample = round(float(self.onset_frac) * n)
        onset_sample = max(1, min(onset_sample, n - 1))
        onset_time = onset_sample / fs

        stop_time = self.T_s
        rate = self.ramp_rate_hzs if self.df_max_hz else 0.0
        if rate:
            stop_time = min(stop_time, onset_time + abs(self.df_max_hz / rate))
        f_true, phi, r_true = linear_ramp(
            t,
            onset_time,
            stop_time,
            self.f0_hz,
            rate,
            self.phi0_rad,
        )

        A = np.full(n, float(self.A0))
        v = (A * np.sin(phi)).reshape(-1, 1)

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f0_hz),
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v,
            roco_f_true=r_true,
            schema={
                "scenario_id": self.scenario_id,
                "seed": int(self.seed),
                "fs_hz": fs,
                "f0_hz": float(self.f0_hz),
                "ramp_rate_hzs": float(self.ramp_rate_hzs),
                "onset_frac": float(self.onset_frac),
                "df_max_hz": float(self.df_max_hz),
                "T_s": float(self.T_s),
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "onset_time_s": onset_time,
                "event_times_s": [onset_time]
                + ([stop_time] if stop_time < self.T_s else []),
                "modifiers": [],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
