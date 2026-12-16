"""
openfreqbench/scenarios/g3/e10_am_modulation.py

G3_E10_AM_Modulation — 60 Hz carrier with sinusoidal amplitude modulation.

Signal model:
    A(t) = A0 * [1 + mod_depth * sin(2*pi*mod_freq_hz*t)]
    phi(t) = 2*pi*f_carrier*t         (constant frequency)
    v(t)   = A(t) * sin(phi(t))

True frequency is constant at f_carrier = 60 Hz throughout.  The AM
envelope at mod_freq_hz = 5 Hz with 10% depth exercises estimators that
are sensitive to amplitude fluctuations (e.g., instantaneous frequency
via analytic signal, zero-crossing methods with amplitude weighting).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.timebase import check_seed, make_time


@dataclass
class G3_E10_AM_Modulation(ScenarioBase):
    """
    60 Hz carrier with sinusoidal amplitude modulation at mod_freq_hz, depth mod_depth.

    The true instantaneous frequency is constant at f_carrier = 60 Hz; only
    the envelope oscillates.  mod_freq_hz = 5 Hz and mod_depth = 0.10 (10%)
    represent typical sub-synchronous oscillations.  Tests immunity of
    frequency estimators to amplitude modulation artefacts.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    f_carrier: float = 60.0
    mod_freq_hz: float = 5.0
    mod_depth: float = 0.10
    scenario_id: ClassVar[str] = "G3_E10_AM_Modulation"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "mod_freq_hz": "mod_freq_hz",
        "mod_depth": "mod_depth",
    }

    def build(self) -> ScenarioOutput:
        check_seed(self.seed)
        if not 0 < self.mod_freq_hz < self.f_carrier:
            raise ValueError("mod_freq_hz must be positive and below f_carrier")
        if not 0 <= self.mod_depth <= 1:
            raise ValueError("mod_depth must be in [0, 1]")
        t = make_time(self.fs_hz, self.T_s, max_hz=self.f_carrier + self.mod_freq_hz)
        envelope = 1.0 + self.mod_depth * np.sin(2 * np.pi * self.mod_freq_hz * t)
        phi = 2 * np.pi * self.f_carrier * t
        self.state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=self.f_carrier,
            seed=self.seed,
            f_true=np.full_like(t, self.f_carrier),
            phi=phi,
            A=envelope,
            v=(envelope * np.sin(phi))[:, None],
            roco_f_true=np.zeros_like(t),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": "1.0.0",
                "seed": self.seed,
                "fs_hz": self.fs_hz,
                "T_s": self.T_s,
                "f_nom_hz": self.f_carrier,
                "mod_freq_hz": self.mod_freq_hz,
                "mod_depth": self.mod_depth,
                "modifiers": [{"type": "amplitude_modulation"}],
            },
        )
        return ScenarioOutput(self.scenario_id, self.state)
