"""
openfreqbench/scenarios/g3/e14_noise_harmonics.py

G3_E14_Noise_Harmonics — 60 Hz fundamental plus selected odd harmonics at THD = 5%.

Signal model:
    v(t) = A0 * sin(2*pi*f_fund*t)
         + sum_{k in harmonics} A_k * sin(2*pi*k*f_fund*t)

    where A_k are chosen such that
        THD = sqrt(sum_k A_k^2) / A0 = thd
    and all harmonic amplitudes are equal: A_k = thd * A0 / sqrt(len(harmonics)).

Default harmonics: [3, 5, 7] (3rd, 5th, 7th) — dominant in power systems.
True frequency is constant at f_fund = 60 Hz throughout.

Harmonic distortion is a pervasive power-quality issue.  DFT-based estimators
may exhibit spectral leakage; zero-crossing estimators may be confused by
waveform distortion.  THD = 5% is the IEC 61000-2-2 planning level.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G3_E14_Noise_Harmonics(ScenarioBase):
    """
    60 Hz fundamental plus 3rd, 5th, and 7th harmonics at THD = 5%.

    Harmonic amplitudes are distributed equally across the three harmonic
    orders so that their combined THD equals the specified value.  True
    frequency is constant at f_fund = 60 Hz.  Tests spectral selectivity
    and harmonic immunity of frequency estimators.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    f_fund: float = 60.0
    A0: float = 1.0
    phi0_rad: float = 0.0
    thd: float = 0.05
    harmonics: list[int] = field(default_factory=lambda: [3, 5, 7])
    scenario_id: ClassVar[str] = "G3_E14_Noise_Harmonics"
    schema_version: ClassVar[str] = "1.0.0"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "thd": "thd",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        n = max(2, round(self.T_s * fs))
        t = np.arange(n, dtype=float) / fs

        f_true = np.full(n, float(self.f_fund))
        A0 = float(self.A0)

        # Fundamental
        phi_fund = float(self.phi0_rad) + 2.0 * np.pi * float(self.f_fund) * t
        v = A0 * np.sin(phi_fund)

        # Equal-amplitude harmonics at combined THD
        h_list = list(self.harmonics)
        if h_list:
            A_h = float(self.thd) * A0 / np.sqrt(len(h_list))
            for k in h_list:
                v = v + A_h * np.sin(2.0 * np.pi * k * float(self.f_fund) * t)

        A_arr = np.full(n, A0)
        v_shaped = v.reshape(-1, 1)

        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=float(self.f_fund),
            seed=int(self.seed),
            f_true=f_true,
            phi=phi_fund,
            A=A_arr,
            v=v_shaped,
            roco_f_true=np.zeros(n, dtype=float),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": self.schema_version,
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "f_fund": float(self.f_fund),
                "A0": A0,
                "phi0_rad": float(self.phi0_rad),
                "thd": float(self.thd),
                "harmonics": h_list,
                "harmonic_amplitude": float(self.thd)
                * A0
                / max(1, np.sqrt(len(h_list))),
                "modifiers": [
                    {"type": "harmonics", "orders": h_list, "thd": float(self.thd)},
                ],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
