"""Single-event inverter-based resource fault waveform."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
import math
from typing import Any, ClassVar, Literal

import numpy as np

from openfreqbench.scenarios._base import ScenarioBase, ScenarioOutput, ScenarioState


@dataclass
class IbrFaultV1(ScenarioBase):
    """Generate a voltage sag, phase jump and decaying DC offset at a frequency event."""

    scenario_id: ClassVar[str] = "IBR_Fault_v1"
    tuning_map: ClassVar[dict[str, str]] = {"seed": "seed"}
    fs_hz: float = 10000.0
    duration_s: float = 2.0
    seed: int = 42
    event_s: float = 0.5
    nominal_hz: float = 60.0
    mode: Literal["ramp", "step"] = "ramp"
    rocof_hz_s: float | None = -2.0
    ramp_duration_s: float = 1.0
    post_hz: float | None = None
    sag_pu: float = 0.75
    phase_jump_rad: float = math.pi / 4
    dc_pu: float = 0.15
    dc_tau_s: float = 0.03
    noise_std_pu: float = 0.005

    @classmethod
    def from_parameters(cls, parameters: Mapping[str, Any]) -> IbrFaultV1:
        """Validate resolved parameters before allocating waveform arrays."""
        scenario = cls(**parameters)
        scenario._validate()
        return scenario

    def _validate(self) -> None:
        values = (
            self.fs_hz,
            self.duration_s,
            self.event_s,
            self.nominal_hz,
            self.ramp_duration_s,
            self.sag_pu,
            self.phase_jump_rad,
            self.dc_pu,
            self.dc_tau_s,
            self.noise_std_pu,
        )
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Scenario parameters must be finite")
        if (
            self.fs_hz <= 0
            or self.duration_s <= 0
            or round(self.fs_hz * self.duration_s) < 2
        ):
            raise ValueError(
                "Sampling rate and duration must provide at least two samples",
            )
        if not 0 < self.event_s < self.duration_s:
            raise ValueError("event_s must be inside the scenario duration")
        if self.nominal_hz <= 0 or self.ramp_duration_s <= 0 or self.dc_tau_s <= 0:
            raise ValueError("Nominal frequency and time constants must be positive")
        if not 0 <= self.sag_pu <= 1 or self.noise_std_pu < 0:
            raise ValueError(
                "sag_pu must be in [0, 1] and noise_std_pu must be nonnegative",
            )
        if not isinstance(self.seed, int | np.integer) or self.seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        if self.mode == "ramp":
            if (
                self.post_hz is not None
                or self.rocof_hz_s is None
                or not math.isfinite(self.rocof_hz_s)
            ):
                raise ValueError(
                    "Ramp mode requires finite rocof_hz_s and post_hz=None",
                )
            if self.nominal_hz + self.rocof_hz_s * self.ramp_duration_s <= 0:
                raise ValueError("Ramp must end at a positive frequency")
        elif self.mode == "step":
            if (
                self.rocof_hz_s is not None
                or self.post_hz is None
                or not math.isfinite(self.post_hz)
                or self.post_hz <= 0
            ):
                raise ValueError(
                    "Step mode requires positive finite post_hz and rocof_hz_s=None",
                )
        else:
            raise ValueError("mode must be 'ramp' or 'step'")

    def build(self) -> ScenarioOutput:
        self._validate()
        return self._waveform(self.noise_std_pu)

    def noiseless(self) -> ScenarioOutput:
        """Build the common component of trials that vary only measurement noise."""
        self._validate()
        return self._waveform(0.0)

    def _waveform(self, noise_std_pu: float) -> ScenarioOutput:
        t = np.arange(round(self.fs_hz * self.duration_s), dtype=float) / self.fs_hz
        active = t >= self.event_s
        elapsed = np.maximum(t - self.event_s, 0.0)
        f = np.full(t.shape, self.nominal_hz, dtype=float)
        rocof = np.zeros_like(t)
        if self.mode == "ramp":
            assert self.rocof_hz_s is not None
            ramp_time = np.minimum(elapsed, self.ramp_duration_s)
            f += self.rocof_hz_s * ramp_time
            cycles = self.nominal_hz * t + self.rocof_hz_s * (
                0.5 * ramp_time**2 + self.ramp_duration_s * (elapsed - ramp_time)
            )
            rocof[active & (t < self.event_s + self.ramp_duration_s)] = self.rocof_hz_s
        else:
            assert self.post_hz is not None
            f[active] = self.post_hz
            cycles = self.nominal_hz * t + (self.post_hz - self.nominal_hz) * elapsed

        phi = 2 * np.pi * cycles + self.phase_jump_rad * active
        amplitude = np.where(active, self.sag_pu, 1.0)
        dc = self.dc_pu * np.exp(-elapsed / self.dc_tau_s) * active
        v = amplitude * np.sin(phi) + dc
        if noise_std_pu:
            v += np.random.default_rng(self.seed).normal(0.0, noise_std_pu, t.size)
        state = ScenarioState(
            t=t,
            fs_hz=self.fs_hz,
            f_nom_hz=self.nominal_hz,
            seed=int(self.seed),
            f_true=f,
            phi=phi,
            A=amplitude,
            v=v.reshape(-1, 1),
            roco_f_true=rocof,
            schema={
                "scenario_id": self.scenario_id,
                "parameters": {**asdict(self), "noise_std_pu": noise_std_pu},
                "event_s": self.event_s,
                "event_times_s": [self.event_s]
                + (
                    [self.event_s + self.ramp_duration_s]
                    if self.mode == "ramp"
                    and self.event_s + self.ramp_duration_s < self.duration_s
                    else []
                ),
                "discontinuity_convention": (
                    "Events are right-continuous at t >= event_s. Frequency and ROCOF "
                    "describe regular phase derivatives and exclude impulses at jumps. "
                    "ROCOF is zero after the ramp ends."
                ),
            },
        )
        return ScenarioOutput(scenario_id=self.scenario_id, state=state)
