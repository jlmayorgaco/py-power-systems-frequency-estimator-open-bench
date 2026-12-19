"""
openfreqbench/scenarios/g3/e13_impulsive_outliers.py

G3_E13_Impulsive_Outliers — 60 Hz sine with sparse Bernoulli arrivals and signed exponential impulses.

Signal model:
    v(t) = A0 * sin(2*pi*60*t) + n_impulse(t)

    n_impulse(t) = 0                       with probability 1 - impulse_prob
                   ±impulse_sigma * e      with probability impulse_prob
                   (e ~ Exp(1), sign = ±1 with equal probability)

Default: impulse_prob = 0.05 (5% of samples contaminated),
         impulse_sigma = 5.0 (5x unit amplitude).

True frequency is constant at 60 Hz.  Impulsive outliers stress robust
estimators (e.g., median-based zero-crossing, M-estimators) vs. non-robust
least-squares methods.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G3_E13_Impulsive_Outliers(ScenarioBase):
    """
    Pure 60 Hz sine contaminated with sparse Bernoulli arrivals and signed exponential impulses.

    impulse_prob = 0.05 means 5% of samples are independently corrupted.
    impulse_sigma = 5.0 sets the mean absolute impulse magnitude to 5 times the nominal amplitude.
    True frequency is constant at 60 Hz throughout.  Tests estimator
    robustness to large, rare-event noise typical of communication channel
    errors, arc flashes, and switching transients.
    """

    fs_hz: float = 10_000.0
    T_s: float = 2.0
    seed: int = 42
    f_nom: float = 60.0
    A0: float = 1.0
    phi0_rad: float = 0.0
    impulse_prob: float = 0.05
    impulse_sigma: float = 5.0
    scenario_id: ClassVar[str] = "G3_E13_Impulsive_Outliers"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
        "impulse_prob": "impulse_prob",
        "impulse_sigma": "impulse_sigma",
    }

    def build(self) -> ScenarioOutput:
        fs = float(self.fs_hz)
        n = max(2, round(self.T_s * fs))
        t = np.arange(n, dtype=float) / fs

        f_true = np.full(n, float(self.f_nom))
        phi = float(self.phi0_rad) + 2.0 * np.pi * float(self.f_nom) * t
        A = np.full(n, float(self.A0))
        v_clean = float(self.A0) * np.sin(phi)

        # Independent Bernoulli arrivals with signed exponential magnitudes
        rng = np.random.default_rng(int(self.seed))
        mask = rng.random(n) < float(self.impulse_prob)
        n_impulses = int(np.sum(mask))
        if n_impulses > 0:
            magnitudes = float(self.impulse_sigma) * rng.exponential(
                1.0,
                size=n_impulses,
            )
            signs = rng.choice([-1.0, 1.0], size=n_impulses)
            impulses = np.zeros(n, dtype=float)
            impulses[mask] = magnitudes * signs
        else:
            impulses = np.zeros(n, dtype=float)

        v = (v_clean + impulses).reshape(-1, 1)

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
                "seed": int(self.seed),
                "fs_hz": fs,
                "T_s": float(self.T_s),
                "f_nom": float(self.f_nom),
                "A0": float(self.A0),
                "phi0_rad": float(self.phi0_rad),
                "impulse_prob": float(self.impulse_prob),
                "impulse_sigma": float(self.impulse_sigma),
                "n_impulses_seed0": n_impulses,
                "modifiers": [],
            },
        )
        self.state = state
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
