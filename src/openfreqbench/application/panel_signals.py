"""The paired F01-F40 experiment. Only synthetic waveforms enter this panel."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib

import numpy as np
from numpy.typing import NDArray

FS = 10000
SEED = 2091217
BLOCKS = 60
EVENT = 3000
Array = NDArray[np.float64]


@dataclass(frozen=True)
class Condition:
    family: str
    value: float | str
    db: int = 50
    noise: str = "white"
    history: int = EVENT


def _conditions() -> dict[str, Condition]:
    fixed = [
        *(Condition("Ramp", v) for v in (-2, 0.25, 0.5, 1, 2, 5, 10, 15, 20)),
        *(Condition("Magnitude", v) for v in (-10, 1, 5, 10, 15, 25, 50)),
        *(Condition("Modulation", v) for v in ("AM", "PM", "Both")),
        *(Condition("Phase", v) for v in (20, 60, -60)),
        *(Condition("Harmonics", v) for v in (2, 6, 12)),
        *(Condition("Ringdown", v, v) for v in (60, 50, 40, 30, 20)),
        Condition("Step", 1),
        Condition("Tone", 0),
        Condition("Interference", 30),
        *(
            Condition("Composite", v, 30 if v == "Full30" else 50)
            for v in ("Full", "Full30", "Jump", "SagDC", "Negative", "Sag", "DC")
        ),
    ]
    panel = {f"F{i:02}": s for i, s in enumerate(fixed, 1)}
    # Controls change one property relative to F34 or F32. Keep them separate.
    panel.update(
        N01=Condition("Composite", "Full", noise="ar1"),
        N02=Condition("Composite", "Full", noise="laplace"),
        N03=Condition("Composite", "Full", noise="sparse"),
        H01=Condition("Composite", "Full", history=1000),
        H02=Condition("Tone", 0, history=1000),
    )
    return panel


CONDITIONS = _conditions()
PRIMARY = tuple(k for k in CONDITIONS if k.startswith("F"))


def array_hash(a: Array) -> str:
    return hashlib.sha256(np.asarray(a, dtype="<f8").tobytes()).hexdigest()


def _draws(seed: int, block: int, noise: str) -> tuple[float, Array]:
    rng = np.random.default_rng(np.random.SeedSequence([seed, block]))
    phase = float(rng.uniform(-np.pi, np.pi))
    rng.integers(0, 256)  # Reserved offset in the original paired draw sequence.
    z = rng.standard_normal(8256)[255:]
    if noise == "ar1":
        rho = 0.95
        scale = np.sqrt(1 - rho * rho)
        for n in range(1, z.size):
            z[n] = rho * z[n - 1] + scale * z[n]
    elif noise == "laplace":
        z = rng.laplace(0, 1 / np.sqrt(2), z.size)
    elif noise == "sparse":
        z *= 10 * (rng.random(z.size) < 0.01)
    return phase, z


def generate(
    case: str,
    block: int,
    seed: int = SEED,
) -> tuple[Array, Array, Array, float]:
    """Return time, phase-A pu, regular phase derivative in Hz and phase at the event before the jump."""
    if case not in CONDITIONS or type(block) is not int or not 0 <= block < BLOCKS:
        raise ValueError("Unknown case or block")
    spec = CONDITIONS[case]
    family, value = spec.family, spec.value
    phi, noise = _draws(seed, block, spec.noise)
    k = np.arange(-EVENT, 5001)
    t = k / FS
    u = np.maximum(t, 0.0)
    on = k >= 0
    slope = float(value) if family == "Ramp" else -2 if family == "Composite" else 0
    ref = 60 + slope * u
    phase = phi + 2 * np.pi * (60 * t + 0.5 * slope * u**2)
    amp = np.ones_like(t)
    extra = np.zeros_like(t)
    if family == "Magnitude":
        amp[on] += float(value) / 100
    elif family == "Step":
        phase += 2 * np.pi * float(value) * u
        ref[on] += float(value)
    elif family == "Phase":
        phase[on] += np.deg2rad(float(value))
    elif family == "Modulation":
        if value != "PM":
            amp += 0.1 * np.sin(4 * np.pi * u)
        if value != "AM":
            phase += 0.1 * np.sin(4 * np.pi * u)
            ref[on] += 0.2 * np.cos(4 * np.pi * u[on])
    elif family == "Harmonics":
        extra[on] = (
            float(value)
            / 100
            * (0.8 * np.sin(3 * phase[on]) + 0.6 * np.sin(5 * phase[on]))
        )
    elif family == "Ringdown":
        exponent = -5 + 2j * np.pi * 4
        phase += 2 * np.pi * ((np.exp(exponent * u) - 1) / exponent).real
        ref[on] += np.exp(exponent * u[on]).real
    elif family == "Interference":
        extra[on] = 0.10 * np.sin(2 * np.pi * float(value) * u[on])
    elif family == "Composite":
        combined = value in ("Full", "Full30", "Negative")
        if combined or value == "Jump":
            phase[on] += (-1 if value == "Negative" else 1) * np.pi / 4
        if combined or value in ("Sag", "SagDC"):
            amp[on] = 0.75
        if combined or value in ("DC", "SagDC"):
            extra[on] = 0.15 * np.exp(-u[on] / 0.03)
    clean = amp * np.sin(phase) + extra
    measured = clean + 10.0 ** (-spec.db / 20) / np.sqrt(2) * noise
    start = EVENT - spec.history
    return np.arange(len(t) - start) / FS, measured[start:], ref[start:], phi
