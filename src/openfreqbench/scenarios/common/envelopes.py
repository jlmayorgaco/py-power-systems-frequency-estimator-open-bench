"""Amplitude/frequency envelope profiles: steps, ramps, chirps, modulations."""

from __future__ import annotations

import numpy as np

from openfreqbench.scenarios._base import Array


def linear_ramp(
    t: Array,
    start_s: float,
    stop_s: float,
    initial_hz: float,
    rate_hz_s: float,
    phi0_rad: float,
) -> tuple[Array, Array, Array]:
    """Return Hz, rad and Hz/s using the exact integral of a bounded ramp."""
    if not 0 <= start_s < stop_s:
        raise ValueError("The ramp must start at or after zero and end after its start")
    elapsed = np.maximum(t - start_s, 0.0)
    ramp_time = np.minimum(elapsed, stop_s - start_s)
    frequency = initial_hz + rate_hz_s * ramp_time
    cycles = initial_hz * t + rate_hz_s * ramp_time * (elapsed - 0.5 * ramp_time)
    rocof = np.where((t >= start_s) & (t < stop_s), rate_hz_s, 0.0)
    return frequency, phi0_rad + 2 * np.pi * cycles, rocof
