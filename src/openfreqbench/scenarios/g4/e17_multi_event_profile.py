"""
openfreqbench/scenarios/g4/e17_multi_event_profile.py

G4_E17_Multi_Event_Profile — multi-event sequence testing estimator state persistence.

Event sequence (default t_events = [0.5, 1.5, 2.5]):
    t < 0.5 s  : steady-state 60 Hz, unit amplitude, low noise
    t = 0.5 s  : Event 1 — abrupt voltage magnitude step (+5%)
    t = 1.5 s  : Event 2 — abrupt frequency step (60 → 60.5 Hz)
    t = 2.5 s  : Event 3 — noise level increase (SNR drops by 20 dB)
    t > 2.5 s  : sustained modified conditions until T_s = 4.0 s

The three-event chain exercises whether estimator internal state (filter
memory, PLL integrators, etc.) carries artefacts from earlier events into
the assessment window of later events — a failure mode not revealed by
single-event scenarios.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState
from openfreqbench.scenarios.common.timebase import check_seed, make_time


@dataclass
class G4_E17_Multi_Event_Profile(ScenarioBase):
    """
    Sequential three-event profile: voltage step at t=0.5 s, frequency step at
    t=1.5 s, and noise intensification at t=2.5 s.

    Each event modifies one signal property independently while the others
    persist.  The scenario reveals state-persistence failures, where a
    transient from an earlier event contaminates estimation during a
    later event window.  The 4-second record provides ample pre- and
    post-event analysis regions.
    """

    fs_hz: float = 10_000.0
    T_s: float = 4.0
    seed: int = 42
    t_events: list[float] = field(default_factory=lambda: [0.5, 1.5, 2.5])
    scenario_id: ClassVar[str] = "G4_E17_Multi_Event_Profile"

    tuning_map: ClassVar[dict[str, str]] = {
        "seed": "seed",
    }

    def build(self) -> ScenarioOutput:
        check_seed(self.seed)
        t = make_time(self.fs_hz, self.T_s, max_hz=60.5)
        if len(self.t_events) != 3:
            raise ValueError(
                "t_events must have three times for amplitude, frequency and noise",
            )
        amplitude_s, frequency_s, noise_s = self.t_events
        indices = np.searchsorted(t, self.t_events)
        if (
            not 0 < amplitude_s < frequency_s < noise_s <= t[-1]
            or np.unique(indices).size != 3
        ):
            raise ValueError(
                "t_events must increase on distinct samples inside the record",
            )
        envelope = np.where(t >= amplitude_s, 1.05, 1.0)
        phi = 2 * np.pi * (60 * t + 0.5 * np.maximum(t - frequency_s, 0.0))
        # Set noise relative to the local sine RMS, preserving SNR at the magnitude step.
        snr_db = np.where(t >= noise_s, 40.0, 60.0)
        sigma = envelope / np.sqrt(2.0) * 10 ** (-snr_db / 20.0)
        noise = np.random.default_rng(self.seed).standard_normal(t.size) * sigma
        self.state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=60.0,
            seed=self.seed,
            f_true=np.where(t >= frequency_s, 60.5, 60.0),
            phi=phi,
            A=envelope,
            v=(envelope * np.sin(phi) + noise)[:, None],
            roco_f_true=np.zeros_like(t),
            schema={
                "scenario_id": self.scenario_id,
                "schema_version": "1.0.0",
                "seed": self.seed,
                "fs_hz": self.fs_hz,
                "T_s": self.T_s,
                "f_nom_hz": 60.0,
                "event_times_s": list(self.t_events),
                "modifiers": [
                    {"type": "magnitude_step", "delta_pu": 0.05},
                    {"type": "frequency_step", "delta_hz": 0.5},
                    {"type": "awgn", "snr_db_before": 60.0, "snr_db_after": 40.0},
                ],
            },
        )
        return ScenarioOutput(self.scenario_id, self.state)
