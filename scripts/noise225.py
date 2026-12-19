"""Matched expected-power synthetic noise study, version 225-v1."""

from __future__ import annotations

import numpy as np
from scipy.signal import lfilter


def noise_record(kind, n, seed, *, snr_db=40.0, fs=10000, occupancy=0.01, mean_ms=5.0):
    """Return noise and active mask without realized-power normalization."""
    if n < 1 or fs <= 0 or not 0 < occupancy < 1 or mean_ms <= 0:
        raise ValueError("Invalid noise parameters")
    rng = np.random.default_rng(seed)
    rng.uniform(-np.pi, np.pi)  # Shared phase draw precedes innovations.
    z = rng.standard_normal(n)
    uniforms = rng.random(n)
    background = rng.standard_normal(n)
    active = np.zeros(n, dtype=bool)
    variance = 0.5 * 10 ** (-snr_db / 10)
    if kind == "clean":
        return np.zeros(n), active
    if kind == "gaussian":
        x = z
    elif kind == "ar1":
        rho = 0.95
        x, _ = lfilter(
            [np.sqrt(1 - rho**2)],
            [1, -rho],
            z,
            zi=[(1 - np.sqrt(1 - rho**2)) * z[0]],
        )
    elif kind == "laplace":
        u = np.clip(uniforms, np.finfo(float).eps, 1 - np.finfo(float).eps) - 0.5
        x = -np.sign(u) * np.log1p(-2 * np.abs(u)) / np.sqrt(2)
    elif kind in ("sparse", "clustered"):
        if kind == "sparse":
            active = uniforms < occupancy
        else:
            length = mean_ms * fs / 1000
            leave = 1 / length
            enter = occupancy * leave / (1 - occupancy)
            if leave > 1 or enter > 1:
                raise ValueError("Invalid stationary transition probabilities")
            state = uniforms[0] < occupancy
            start = 0
            for i in range(1, n):
                if uniforms[i] < (leave if state else enter):
                    active[start:i] = state
                    start, state = i, not state
            active[start:] = state
        x = np.sqrt(0.2) * background + np.sqrt(0.8 / occupancy) * z * active
    else:
        raise ValueError(f"Unknown noise kind {kind}")
    return np.sqrt(variance) * x, active


def phase_draw(seed):
    return float(np.random.default_rng(seed).uniform(-np.pi, np.pi))


def signal_record(severity, phase, fs=10000):
    t = np.arange(-3000, 5001) / fs
    u = np.maximum(t, 0)
    on = t >= 0
    ref = 60 - 2 * u
    angle = phase + 2 * np.pi * (60 * t - u**2)
    amp = np.ones(len(t))
    extra = np.zeros(len(t))
    if severity == "composite":
        angle[on] += np.pi / 4
        amp[on] = 0.75
        extra[on] = 0.15 * np.exp(-u[on] / 0.03)
    elif severity != "ramp":
        raise ValueError(severity)
    return amp * np.sin(angle) + extra, ref


def estimate(v, window, fs=10000):
    """Causal complex demodulation, backward phase difference over one window."""
    t = np.arange(len(v)) / fs
    mixed = v * np.exp(-2j * np.pi * 60 * t)
    cumulative = np.concatenate(([0j], np.cumsum(mixed)))
    phasor = np.zeros(len(v), dtype=complex)
    phasor[window - 1 :] = (cumulative[window:] - cumulative[:-window]) / window
    phase = np.unwrap(np.angle(phasor[window - 1 :]))
    out = np.full(len(v), 60.0)
    out[window:] = 60 + np.diff(phase) * fs / (2 * np.pi)
    return out
