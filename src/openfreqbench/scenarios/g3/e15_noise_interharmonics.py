"""
openfreqbench/scenarios/g3/e15_noise_interharmonics.py

G3_E15_Noise_Interharmonics — 60 Hz signal with non-integer interharmonic components.

Signal model:
    v(t) = A0 * sin(2*pi*f_fund*t)
         + sum_{f_ih in interharmonics} inter_amp * sin(2*pi*f_ih*t + phi_ih)

Default interharmonics: [135.0, 210.0] Hz at inter_amp = 0.05 (5% each).

Interharmonics at non-integer multiples of the fundamental arise from cyclo-
converters, arc furnaces, and wind turbines.  Unlike harmonics they do not
lock to the fundamental period, causing DFT bin smearing and beat patterns
in zero-crossing methods.  True frequency is constant at f_fund = 60 Hz.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G3_E15_Noise_Interharmonics(ScenarioBase):
    """
    60 Hz signal with interharmonic components at 135 Hz and 210 Hz (5% each).

    The interharmonics are at non-integer multiples of the 60 Hz fundamental,
    producing slowly-varying beat envelopes.  True frequency is constant at
    f_fund = 60 Hz.  inter_amp = 0.05 places each interharmonic at 5% of the
    fundamental amplitude.  Tests estimator immunity to non-synchronous
    spectral interference.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    f_fund: float = 60.0
    interharmonics: list[float] = field(default_factory=lambda: [135.0, 210.0])
    inter_amp: float = 0.05
    scenario_id: ClassVar[str] = "G3_E15_Noise_Interharmonics"
    schema_version: ClassVar[str] = "1.0.0"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "inter_amp": "inter_amp",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        if fs <= 0 or self.T_s <= 0 or self.inter_amp < 0:
            raise ValueError(
                "Require positive sampling/duration and nonnegative amplitude",
            )
        n = max(2, round(float(self.T_s) * fs))
        t = np.arange(n, dtype=float) / fs
        f0 = float(self.f_fund)
        phi = 2.0 * np.pi * f0 * t
        v = np.sin(phi)
        for freq in self.interharmonics:
            if freq <= 0 or np.isclose(freq / f0, round(freq / f0)):
                raise ValueError(
                    "Interharmonic frequencies must be positive and noninteger multiples",
                )
            v += float(self.inter_amp) * np.sin(2.0 * np.pi * float(freq) * t)
        f_true = np.full(n, f0)
        A = np.ones(n)
        state = ScenarioState(
            t=t,
            fs_hz=fs,
            f_nom_hz=f0,
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=A,
            v=v.reshape(-1, 1),
            roco_f_true=np.zeros(n),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": self.schema_version,
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "f_fund_hz": f0,
                "interharmonics_hz": [float(f) for f in self.interharmonics],
                "inter_amp_pu": float(self.inter_amp),
                "modifiers": [
                    {"type": "interharmonic", "amplitude_pu": float(self.inter_amp)},
                ],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
