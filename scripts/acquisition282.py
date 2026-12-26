"""Seeded acquisition errors on the matched 225-v1 signals, version 282-v1.

Only the voltage changes. The reference stays on the labelled time grid.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scripts.tracking271 import crossing

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000
EVENT = 3000
N = 8001
# SeedSequence pads with zeros, so [seed, block, 0] would repeat the 225 stream.
JITTER_STREAM, LOSS_STREAM = 1, 2

Array = NDArray[np.float64]
Mask = NDArray[np.bool_]


@dataclass(frozen=True)
class Acquisition:
    """One acquisition chain. Units are in the field names."""

    jitter_us: float = 0.0
    drift_ppm: float = 0.0
    clip_pu: float | None = None
    adc_bits: int | None = None
    adc_range_pu: float = 2.0
    loss_prob: float = 0.0
    gap: tuple[int, int] | None = None
    repair: str = "none"
    linear_delay_samples: int = 10

    def __post_init__(self) -> None:
        if not (np.isfinite(self.jitter_us) and self.jitter_us >= 0):
            raise ValueError("jitter_us must be finite and nonnegative")
        if not (np.isfinite(self.drift_ppm) and abs(self.drift_ppm) < 1e6):
            raise ValueError("drift_ppm must be finite and below 1e6 in magnitude")
        if self.clip_pu is not None and not self.clip_pu > 0:
            raise ValueError("clip_pu must be positive")
        if self.adc_bits is not None and not 2 <= self.adc_bits <= 32:
            raise ValueError("adc_bits must lie in 2..32")
        if not self.adc_range_pu > 0:
            raise ValueError("adc_range_pu must be positive")
        if not 0 <= self.loss_prob < 1:
            raise ValueError("loss_prob must lie in [0, 1)")
        if self.gap is not None and not 0 <= self.gap[0] < self.gap[1]:
            raise ValueError("gap must be a nonempty index interval")
        if self.repair not in ("none", "hold", "linear"):
            raise ValueError(f"Unknown repair {self.repair!r}")
        if self.linear_delay_samples < 1:
            raise ValueError("linear_delay_samples must be positive")

    def latency_samples(self) -> int:
        """Delay added by the repair stage, charged to the estimate."""
        return self.linear_delay_samples if self.repair == "linear" else 0


@dataclass(frozen=True, eq=False)
class Record:
    """Delivered voltage, observation mask and an independent reference."""

    voltage: Array
    delivered: Array
    observed: Mask
    analog: Array
    offset_s: Array
    reference_hz: Array


def labels() -> Array:
    """Nominal sample times in seconds, with the event at zero."""
    return np.arange(-EVENT, N - EVENT) / FS


def waveform(severity: str, phase: float, nominal: float, tau: Array) -> Array:
    """Evaluate the analytic voltage at arbitrary true instants."""
    u = np.maximum(tau, 0)
    on = tau >= 0
    if severity == "tone":
        return np.asarray(np.sin(phase + 2 * np.pi * (nominal * tau)))
    if severity not in ("ramp", "composite"):
        raise ValueError(severity)
    angle = phase + 2 * np.pi * (nominal * tau - u**2)
    amp = np.ones(len(tau))
    extra = np.zeros(len(tau))
    if severity == "composite":
        angle[on] += np.pi / 4
        amp[on] = 0.75
        extra[on] = 0.15 * np.exp(-u[on] / 0.03)
    return np.asarray(amp * np.sin(angle) + extra)


def reference(severity: str, nominal: float) -> Array:
    """Regular phase derivative on the labelled grid, without the jump impulse."""
    slope = 0 if severity == "tone" else 2
    return np.asarray(nominal - slope * np.maximum(labels(), 0))


def clock_offset(spec: Acquisition, identity: list[int]) -> Array:
    """True minus labelled sampling time in seconds. Drift starts at sample zero."""
    t = labels()
    offset = 1e-6 * spec.drift_ppm * (t - t[0])
    if spec.jitter_us:
        rng = np.random.default_rng([*identity, JITTER_STREAM])
        offset = offset + 1e-6 * spec.jitter_us * rng.standard_normal(N)
    if np.any(np.diff(t + offset) <= 0):
        raise ValueError("Clock error reorders the sampling instants")
    return np.asarray(offset)


def quantize(v: Array, bits: int, full_scale: float) -> Array:
    """Mid-tread quantizer with two's complement codes and saturation."""
    half = 2 ** (bits - 1)
    step = full_scale / half
    return np.asarray(np.clip(np.rint(v / step), -half, half - 1) * step)


def observed_mask(spec: Acquisition, identity: list[int]) -> Mask:
    """Return True where a sample is delivered."""
    observed = np.ones(N, dtype=bool)
    if spec.loss_prob:
        rng = np.random.default_rng([*identity, LOSS_STREAM])
        observed &= rng.random(N) >= spec.loss_prob
    if spec.gap is not None:
        if spec.gap[1] > N:
            raise ValueError("gap exceeds the record")
        observed[slice(*spec.gap)] = False
    return observed


def repair(v: Array, method: str, delay: int) -> Array:
    """Fill NaN causally. The output at k uses inputs up to k only.

    ``linear`` returns the input delayed by ``delay`` samples. During the first
    ``delay`` instants it repeats the first value.
    """
    if method == "none":
        return v.copy()
    index = np.arange(len(v))
    good = np.isfinite(v)
    last = np.maximum.accumulate(np.where(good, index, -1))
    held = np.where(last >= 0, v[last], 0.0)
    if method == "hold":
        return held
    if method != "linear":
        raise ValueError(f"Unknown repair {method!r}")
    following = np.minimum.accumulate(np.where(good, index, len(v))[::-1])[::-1]
    usable = ~good & (last >= 0) & (following < len(v)) & (following - index <= delay)
    a, b, i = last[usable], following[usable], index[usable]
    filled = held.copy()
    filled[usable] = v[a] + (v[b] - v[a]) * (i - a) / (b - a)
    return np.r_[np.full(min(delay, len(v)), held[0]), filled][: len(v)]


def acquire(
    severity: str,
    phase: float,
    nominal: float,
    noise: Array,
    spec: Acquisition,
    identity: list[int],
) -> Record:
    """Apply the registered chain to one matched signal."""
    offset = clock_offset(spec, identity)
    analog = waveform(severity, phase, nominal, labels() + offset) + noise
    v = analog
    if spec.clip_pu is not None:
        v = np.clip(v, -spec.clip_pu, spec.clip_pu)
    if spec.adc_bits is not None:
        v = quantize(v, spec.adc_bits, spec.adc_range_pu)
    observed = observed_mask(spec, identity)
    delivered = np.where(observed, v, np.nan)
    return Record(
        repair(delivered, spec.repair, spec.linear_delay_samples),
        delivered,
        observed,
        analog,
        offset,
        reference(severity, nominal),
    )


def _touches(missing: Mask, length: int) -> Mask:
    """Flag instants whose last ``length`` samples include a missing one."""
    total = np.r_[0, np.cumsum(missing)]
    end = np.arange(1, len(missing) + 1)
    return np.asarray(total[end] - total[np.maximum(end - length, 0)] > 0)


def hann3c(v: Array, nominal: int) -> tuple[Array, Mask]:
    """Causal demodulation over three nominal cycles, a whole sample count."""
    window = 3 * FS // nominal
    missing = ~np.isfinite(v)
    k = np.arange(len(v))
    mixed = np.where(missing, 0, v) * np.exp(-2j * np.pi * nominal * k / FS)
    taps = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(window) / window)
    phasor = np.convolve(mixed, taps)[: len(v)]
    out = np.full(len(v), np.nan)
    turn = np.angle(phasor[1:] * np.conj(phasor[:-1]))
    out[window:] = nominal + turn[window - 1 :] * FS / (2 * np.pi)
    valid = (k >= window) & ~_touches(missing, window + 1)
    return np.where(valid, out, np.nan), valid


def ipdft(v: Array) -> tuple[Array, Mask]:
    """Registered estimator. Reject frames that contain a missing sample.

    For a frame with NaN the estimator reports a valid 48.8 Hz, the first bin of
    its search range, so its own mask cannot be used for unrepaired records.
    """
    size, hop = 1024, 512
    estimator = EstimatorRegistry.get("IpDFT")(
        config={
            "fs": float(FS),
            "window_size": size,
            "interpolation_policy": "hann-v1",
        },
    )
    y, valid = estimator.run_with_mask(v)
    k = np.arange(len(v))
    frame_end = np.maximum((k - size + 1) // hop, 0) * hop + size - 1
    bad = _touches(~np.isfinite(v), size)
    valid = valid & ~bad[np.minimum(frame_end, len(v) - 1)]
    return np.where(valid, y, np.nan), valid


def rising(v: Array) -> tuple[Array, Mask]:
    """Registered 271-v1 detector. It refuses nonfinite observations."""
    if not np.isfinite(v).all():
        return np.full(len(v), np.nan), np.zeros(len(v), dtype=bool)
    y = crossing(np.arange(len(v)) / FS, v)[0]
    return y, np.isfinite(y)


def estimates(v: Array, nominal: int) -> dict[str, tuple[Array, Mask]]:
    """Run every method on the same delivered voltage."""
    return {"crossing": rising(v), "hann3c": hann3c(v, nominal), "ipdft": ipdft(v)}
