"""Versioned monophase tone, frequency step, and frequency ramp controls.

The existing G1 family includes pure 50/60 Hz tones and noise variants. G2
contains frequency steps and ramps. This versioned scenario gives both event
families one analytic phase convention and supports either nominal frequency
and both disturbance signs without changing the legacy IDs.
All parameters use seconds, Hz, Hz/s, radians, and per-unit voltage.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import ClassVar, Literal

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class G1_DynamicCatalogV1(ScenarioBase):
    """Deterministic tone or phase-continuous frequency event, schema 1.0.0."""

    scenario_id: ClassVar[str] = "G1_DynamicCatalog_v1"
    schema_version: ClassVar[str] = "1.0.0"

    fs_hz: float = 10_000.0
    duration_s: float = 2.0
    nominal_hz: float = 60.0
    mode: Literal["tone", "step", "ramp"] = "tone"
    event_s: float = 0.5
    step_delta_hz: float = 1.0
    ramp_rate_hz_s: float = 1.0
    ramp_duration_s: float = 1.0
    amplitude_pu: float = 1.0
    phase0_rad: float = 0.0
    noise_std_pu: float = 0.0
    seed: int = 0

    def _validate(self) -> None:
        numeric = (
            self.fs_hz,
            self.duration_s,
            self.nominal_hz,
            self.event_s,
            self.step_delta_hz,
            self.ramp_rate_hz_s,
            self.ramp_duration_s,
            self.amplitude_pu,
            self.phase0_rad,
            self.noise_std_pu,
        )
        if not all(math.isfinite(value) for value in numeric):
            raise ValueError("Scenario parameters must be finite")
        if (
            self.fs_hz <= 0
            or self.duration_s <= 0
            or round(self.fs_hz * self.duration_s) < 2
        ):
            raise ValueError(
                "Sampling rate and duration must provide at least two samples",
            )
        if self.nominal_hz not in (50.0, 60.0):
            raise ValueError("nominal_hz must be 50 or 60 Hz")
        if not 0 <= self.event_s < self.duration_s:
            raise ValueError("event_s must be inside the scenario duration")
        if self.ramp_duration_s <= 0 or self.amplitude_pu < 0 or self.noise_std_pu < 0:
            raise ValueError(
                "Ramp duration must be positive; amplitude and noise nonnegative",
            )
        if not isinstance(self.seed, int | np.integer) or self.seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        if self.mode not in ("tone", "step", "ramp"):
            raise ValueError("mode must be 'tone', 'step', or 'ramp'")
        final_hz = self.nominal_hz + (
            self.step_delta_hz
            if self.mode == "step"
            else self.ramp_rate_hz_s * self.ramp_duration_s
        )
        if self.mode != "tone" and final_hz <= 0:
            raise ValueError("Event must not produce a nonpositive frequency")

    def build(self) -> ScenarioOutput:
        self._validate()
        n = round(self.fs_hz * self.duration_s)
        t = np.arange(n, dtype=float) / self.fs_hz
        elapsed = np.maximum(t - self.event_s, 0.0)
        f_true = np.full(n, self.nominal_hz, dtype=float)
        rocof = np.zeros(n, dtype=float)

        if self.mode == "step":
            active = t >= self.event_s
            f_true[active] = self.nominal_hz + self.step_delta_hz
            cycles = self.nominal_hz * t + self.step_delta_hz * elapsed
        elif self.mode == "ramp":
            ramp_elapsed = np.minimum(elapsed, self.ramp_duration_s)
            f_true += self.ramp_rate_hz_s * ramp_elapsed
            cycles = self.nominal_hz * t + self.ramp_rate_hz_s * (
                0.5 * ramp_elapsed**2 + self.ramp_duration_s * (elapsed - ramp_elapsed)
            )
            rocof[(t >= self.event_s) & (t < self.event_s + self.ramp_duration_s)] = (
                self.ramp_rate_hz_s
            )
        else:
            cycles = self.nominal_hz * t

        # Frequency steps are right-continuous and phase-continuous. At ramp
        # onset/end, phase and frequency are continuous while RoCoF changes.
        phi = self.phase0_rad + 2.0 * np.pi * cycles
        voltage = self.amplitude_pu * np.sin(phi)
        if self.noise_std_pu:
            voltage += np.random.default_rng(int(self.seed)).normal(
                0.0,
                self.noise_std_pu,
                n,
            )

        state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=self.nominal_hz,
            seed=int(self.seed),
            f_true=f_true,
            phi=phi,
            A=np.full(n, self.amplitude_pu),
            v=voltage.reshape(-1, 1),
            roco_f_true=rocof,
            schema={
                "scenario_id": self.scenario_id,
                "scenario_version": self.schema_version,
                "parameters": asdict(self),
                "units": {
                    "time": "s",
                    "frequency": "Hz",
                    "rocof": "Hz/s",
                    "phase": "rad",
                    "voltage": "p.u.",
                },
                "event_s": self.event_s,
                "event_convention": "Right-continuous frequency event; phase has no impulse. Ramp RoCoF is zero outside the open ramp interior.",
            },
        )
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
