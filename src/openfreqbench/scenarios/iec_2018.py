"""Analytic phase-A inputs for a fixed subset of the 2018 frequency tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from openfreqbench.metrics.iec_2018 import Profile

SAMPLES_PER_REPORT = 160
Array = np.ndarray[Any, Any]


@dataclass(frozen=True)
class Signal:
    name: str
    fs_hz: int
    time: Array
    voltage: Array
    frequency: Array
    slope: int
    reports: Array
    edge_frames: int


def signal(profile: Profile, name: str) -> Signal:
    """Integrate a continuous frequency law. Keep one second of startup outside scoring."""
    fps = profile.nominal_hz
    fs = fps * SAMPLES_PER_REPORT
    span = profile.span_hz
    offsets = {"low": -span, "nominal": 0, "high": span}
    if name not in (*offsets, "rising", "falling"):
        raise ValueError("Unknown signal")
    slope = {"rising": 1, "falling": -1}.get(name, 0)
    edge = profile.exclusion_frames if slope else 0
    frames = (2 * span if slope else 5) * fps
    # Ramp transitions are outside the entire +/- span. Score both endpoints.
    start = fps + edge
    ticks = np.arange(start, start + frames + 1, dtype=np.int64)
    reports = ticks * SAMPLES_PER_REPORT
    time = np.arange((start + frames + edge + fps) * SAMPLES_PER_REPORT + 1) / fs
    elapsed = np.clip(time - 1, 0, (frames + 2 * edge) / fps)
    initial = fps + (offsets[name] if not slope else -slope * (span + edge / fps))
    freq = initial + slope * elapsed
    phase_cycles = initial * time + slope * elapsed * (time - 1 - elapsed / 2)
    voltage = np.cos(2 * np.pi * phase_cycles)
    return Signal(name, fs, time, voltage, freq, slope, reports, edge)
