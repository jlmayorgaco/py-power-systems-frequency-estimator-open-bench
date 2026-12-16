"""Vectorized synthetic signal generators with explicit analytic truth."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
import math

import numpy as np
from numpy.typing import ArrayLike, NDArray
import pandas as pd


def generate_frequency_step(
    *,
    f0_hz: float,
    steps: Sequence[tuple[float, float]],
    fs_hz: float,
    duration_s: float,
    amplitude: float = 1.0,
    phase0: float = 0.0,
    phase_continuous: bool = True,
    seed: int | None = None,
) -> tuple[NDArray[np.float64], pd.DataFrame]:
    """Generate a single- or multi-step sinusoid and its analytic truth.

    Each `(t_s, df_hz)` changes frequency by `df_hz` at and after `t_s`.
    With ``phase_continuous=True``, phase is the exact integral of the
    piecewise-constant frequency. Otherwise it resets to ``phase0`` at each
    step, explicitly introducing a phase discontinuity. The frequency
    derivative is zero away from step events and NaN at the first sample
    representing each event: an ideal frequency step has an impulse
    distribution, not a finite RoCoF value.

    The signal is `amplitude * sin(phi_true_rad)`. ``seed`` is retained as
    provenance; this deterministic generator does not add random noise.
    """
    numeric = (f0_hz, fs_hz, duration_s, amplitude, phase0)
    if not all(math.isfinite(value) for value in numeric):
        raise ValueError(
            "Frequency, sample rate, duration, amplitude, and phase must be finite",
        )
    if f0_hz <= 0 or fs_hz <= 0 or duration_s <= 0 or amplitude < 0:
        raise ValueError(
            "Require positive frequency/rate/duration and nonnegative amplitude",
        )
    if f0_hz >= fs_hz / 2:
        raise ValueError("Initial frequency must remain below Nyquist")
    if type(phase_continuous) is not bool:
        raise ValueError("phase_continuous must be a boolean")
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ValueError("seed must be a nonnegative integer or None")
    n_samples = round(fs_hz * duration_s)
    if n_samples < 2:
        raise ValueError("duration_s must produce at least two samples")
    t = np.arange(n_samples, dtype=float) / fs_hz
    event_list: list[tuple[float, float]] = []
    previous_time = -math.inf
    previous_index = -1
    frequency = float(f0_hz)
    for event_time, delta_hz in steps:
        if not math.isfinite(event_time) or not math.isfinite(delta_hz):
            raise ValueError("Step times and frequency deltas must be finite")
        if event_time <= 0 or event_time >= duration_s or event_time <= previous_time:
            raise ValueError(
                "Step times must be strictly increasing inside the signal duration",
            )
        sample_index = int(np.searchsorted(t, event_time, side="left"))
        if sample_index >= n_samples:
            raise ValueError(
                "Every step event must occur no later than the final sample",
            )
        if sample_index == previous_index:
            raise ValueError("Distinct step events must map to distinct sample times")
        frequency += delta_hz
        if frequency <= 0 or frequency >= fs_hz / 2:
            raise ValueError(
                "Every post-step frequency must remain positive and below Nyquist",
            )
        event_list.append((float(event_time), float(delta_hz)))
        previous_time = event_time
        previous_index = sample_index

    f_true = np.full(n_samples, float(f0_hz), dtype=float)
    phi = float(phase0) + 2.0 * np.pi * float(f0_hz) * t
    rocof = np.zeros(n_samples, dtype=float)
    event_id = np.full(n_samples, -1, dtype=int)
    for identifier, (event_time, delta_hz) in enumerate(event_list):
        at_or_after = t >= event_time
        f_true[at_or_after] += delta_hz
        event_sample = int(np.searchsorted(t, event_time, side="left"))
        event_id[event_sample] = identifier
        rocof[event_sample] = np.nan
        if phase_continuous:
            phi[at_or_after] += 2.0 * np.pi * delta_hz * (t[at_or_after] - event_time)
        else:
            phi[at_or_after] = float(phase0) + 2.0 * np.pi * f_true[at_or_after] * (
                t[at_or_after] - event_time
            )
    signal = float(amplitude) * np.sin(phi)
    truth = pd.DataFrame(
        {
            "t": t,
            "f_true_hz": f_true,
            "rocof_true_hz_s": rocof,
            "phi_true_rad": phi,
            "step_event": event_id >= 0,
            "step_event_id": event_id,
        },
    )
    truth.attrs.update(
        {
            "generator": "generate_frequency_step",
            "schema_version": "1.0.0",
            "f0_hz": float(f0_hz),
            "steps_hz": [{"t_s": time, "df_hz": delta} for time, delta in event_list],
            "fs_hz": float(fs_hz),
            "duration_s": float(duration_s),
            "amplitude": float(amplitude),
            "phase0_rad": float(phase0),
            "phase_continuous": bool(phase_continuous),
            "seed": seed,
            "rocof_event_convention": "NaN at event sample; ideal step derivative is an impulse",
            "noise": None,
        },
    )
    return np.asarray(signal, dtype=float), truth


def generate_frequency_ramp(
    *,
    f0_hz: float,
    rocof_hz_s: float,
    fs_hz: float,
    duration_s: float,
    amplitude: float = 1.0,
    phase0: float = 0.0,
    clip_hz: tuple[float, float] | None = None,
    seed: int | None = None,
) -> tuple[NDArray[np.float64], pd.DataFrame]:
    """Generate a linear frequency ramp with exact integrated phase truth.

    RoCoF is in Hz/s. Optional clipping is applied to frequency; truth records
    zero RoCoF while clipped and the requested constant slope in the ramp
    interior. The signal contains no noise by default; ``seed`` is provenance
    only so deterministic ramp signals are not changed to force distinct hashes.
    """
    numeric = (f0_hz, rocof_hz_s, fs_hz, duration_s, amplitude, phase0)
    if not all(math.isfinite(value) for value in numeric):
        raise ValueError("Ramp parameters must be finite")
    if f0_hz <= 0 or fs_hz <= 0 or duration_s <= 0 or amplitude < 0:
        raise ValueError(
            "Require positive frequency/rate/duration and nonnegative amplitude",
        )
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ValueError("seed must be a nonnegative integer or None")
    clip: tuple[float, float] | None = None
    if clip_hz is not None:
        if len(clip_hz) != 2 or not all(math.isfinite(value) for value in clip_hz):
            raise ValueError("clip_hz must contain two finite bounds")
        if clip_hz[0] <= 0 or clip_hz[0] >= clip_hz[1]:
            raise ValueError("clip_hz must be positive and strictly increasing")
        clip = (float(clip_hz[0]), float(clip_hz[1]))

    n_samples = round(fs_hz * duration_s)
    if n_samples < 2:
        raise ValueError("duration_s must produce at least two samples")
    t = np.arange(n_samples, dtype=float) / fs_hz
    raw_frequency = float(f0_hz) + float(rocof_hz_s) * t
    rocof_true: NDArray[np.float64]
    if clip is None:
        f_true = raw_frequency
        rocof_true = np.full(n_samples, float(rocof_hz_s))
        phase_cycles = float(f0_hz) * t + 0.5 * float(rocof_hz_s) * t**2
    else:
        low, high = clip
        f_true = np.clip(raw_frequency, low, high)
        in_ramp = (raw_frequency > low) & (raw_frequency < high)
        rocof_true = np.where(in_ramp, float(rocof_hz_s), 0.0)
        # Integrate each linear or clipped segment analytically, preserving phase.
        knots = [0.0, float(duration_s)]
        if rocof_hz_s != 0:
            knots.extend(
                value
                for bound in (low, high)
                if 0.0
                < (value := (bound - float(f0_hz)) / float(rocof_hz_s))
                < duration_s
            )
        knots = sorted(set(knots))
        phase_cycles = np.zeros(n_samples, dtype=float)
        cumulative = 0.0
        for start, end in pairwise(knots):
            in_segment = (t >= start) & (t <= end)
            delta_t = t[in_segment] - start
            midpoint_frequency = float(
                np.clip(f0_hz + rocof_hz_s * ((start + end) / 2), low, high),
            )
            midpoint_raw = f0_hz + rocof_hz_s * ((start + end) / 2)
            if low < midpoint_raw < high:
                start_frequency = f0_hz + rocof_hz_s * start
                phase_cycles[in_segment] = (
                    cumulative
                    + start_frequency * delta_t
                    + 0.5 * rocof_hz_s * delta_t**2
                )
                segment_area = (
                    start_frequency * (end - start)
                    + 0.5 * rocof_hz_s * (end - start) ** 2
                )
            else:
                phase_cycles[in_segment] = cumulative + midpoint_frequency * delta_t
                segment_area = midpoint_frequency * (end - start)
            cumulative += segment_area
    if np.any(f_true <= 0) or np.any(f_true >= fs_hz / 2):
        raise ValueError("Ramp frequency must remain positive and below Nyquist")
    phi = float(phase0) + 2.0 * np.pi * phase_cycles
    signal = float(amplitude) * np.sin(phi)
    truth = pd.DataFrame(
        {
            "t": t,
            "f_true_hz": f_true,
            "rocof_true_hz_s": rocof_true,
            "phi_true_rad": phi,
        },
    )
    truth.attrs.update(
        {
            "generator": "generate_frequency_ramp",
            "schema_version": "1.0.0",
            "f0_hz": float(f0_hz),
            "rocof_hz_s": float(rocof_hz_s),
            "clip_hz": list(clip) if clip else None,
            "fs_hz": float(fs_hz),
            "duration_s": float(duration_s),
            "amplitude": float(amplitude),
            "phase0_rad": float(phase0),
            "seed": seed,
            "rocof_units": "Hz/s",
            "noise": None,
        },
    )
    return np.asarray(signal, dtype=float), truth


def generate_linear_chirp(
    *,
    f_start_hz: float,
    f_end_hz: float,
    fs_hz: float,
    duration_s: float,
    amplitude: float = 1.0,
    phase0: float = 0.0,
    seed: int | None = None,
) -> tuple[NDArray[np.float64], pd.DataFrame]:
    """Generate a linearly swept tone with exact phase and frame-mid truth.

    The requested endpoint frequencies define a continuous linear profile over
    ``[0, duration_s]``. Samples are evaluated at the midpoint of each
    one-sample frame, ``(n + 0.5) / fs_hz``; the phase is the exact integral
    from time zero. ``seed`` is recorded only; this generator is noise-free.
    """
    numeric = (f_start_hz, f_end_hz, fs_hz, duration_s, amplitude, phase0)
    if not all(math.isfinite(value) for value in numeric):
        raise ValueError("Chirp parameters must be finite")
    if (
        f_start_hz <= 0
        or f_end_hz <= 0
        or fs_hz <= 0
        or duration_s <= 0
        or amplitude < 0
    ):
        raise ValueError(
            "Require positive endpoint frequencies/rate/duration and nonnegative amplitude",
        )
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ValueError("seed must be a nonnegative integer or None")
    if max(f_start_hz, f_end_hz) >= fs_hz / 2:
        raise ValueError("Chirp frequencies must remain below Nyquist")
    n_samples = round(fs_hz * duration_s)
    if n_samples < 2:
        raise ValueError("duration_s must produce at least two frame samples")
    t = (np.arange(n_samples, dtype=float) + 0.5) / fs_hz
    rocof = (float(f_end_hz) - float(f_start_hz)) / float(duration_s)
    f_true = float(f_start_hz) + rocof * t
    phi = float(phase0) + 2.0 * np.pi * (float(f_start_hz) * t + 0.5 * rocof * t**2)
    signal = float(amplitude) * np.sin(phi)
    truth = pd.DataFrame(
        {
            "t": t,
            "f_true_hz": f_true,
            "rocof_true_hz_s": np.full(n_samples, rocof),
            "phi_true_rad": phi,
        },
    )
    truth.attrs.update(
        {
            "generator": "generate_linear_chirp",
            "schema_version": "1.0.0",
            "f_start_hz": float(f_start_hz),
            "f_end_hz": float(f_end_hz),
            "rocof_hz_s": rocof,
            "fs_hz": float(fs_hz),
            "duration_s": float(duration_s),
            "frame_time_convention": "one-sample frame midpoint",
            "amplitude": float(amplitude),
            "phase0_rad": float(phase0),
            "seed": seed,
            "noise": None,
        },
    )
    return np.asarray(signal, dtype=float), truth


def generate_distorted_tone(
    *,
    f0_hz: float,
    fs_hz: float,
    duration_s: float,
    amplitude: float = 1.0,
    phase0: float = 0.0,
    harmonics: Sequence[tuple[int, float, float]] = (),
    interharmonics: Sequence[tuple[float, float, float]] = (),
    amplitude_drift_pu_s: float = 0.0,
    seed: int | None = None,
) -> tuple[NDArray[np.float64], pd.DataFrame]:
    """Generate a fundamental tone with harmonics, interharmonics and drift.

    Each harmonic tuple is `(order, relative_amplitude, phase_rad)`; each
    interharmonic tuple is `(frequency_hz, relative_amplitude, phase_rad)`.
    Relative component amplitudes scale with the instantaneous fundamental
    amplitude. THD is the root-sum-square of harmonic amplitudes divided by
    the fundamental amplitude; interharmonics are reported separately and are
    excluded from THD. The truth table's frequency and RoCoF describe only the
    fundamental. The additive envelope drift is in pu/s.
    """
    numeric = (f0_hz, fs_hz, duration_s, amplitude, phase0, amplitude_drift_pu_s)
    if not all(math.isfinite(value) for value in numeric):
        raise ValueError("Tone parameters must be finite")
    if f0_hz <= 0 or fs_hz <= 0 or duration_s <= 0 or amplitude <= 0:
        raise ValueError("Require positive fundamental/rate/duration/amplitude")
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ValueError("seed must be a nonnegative integer or None")
    n_samples = round(fs_hz * duration_s)
    if n_samples < 2:
        raise ValueError("duration_s must produce at least two samples")
    t = np.arange(n_samples, dtype=float) / fs_hz
    envelope = float(amplitude) + float(amplitude_drift_pu_s) * t
    if np.any(envelope <= 0):
        raise ValueError("Amplitude drift must keep the fundamental amplitude positive")
    harmonic_specs = list(harmonics)
    interharmonic_specs = list(interharmonics)
    orders: set[int] = set()
    component_frequencies: list[float] = [float(f0_hz)]
    for order, rel_amp, phase in harmonic_specs:
        if type(order) is not int or order < 2 or order in orders:
            raise ValueError(
                "Harmonic orders must be distinct integers greater than one",
            )
        if not math.isfinite(rel_amp) or rel_amp < 0 or not math.isfinite(phase):
            raise ValueError(
                "Harmonic amplitudes and phases must be finite; amplitudes nonnegative",
            )
        orders.add(order)
        component_frequencies.append(order * float(f0_hz))
    inter_frequencies: set[float] = set()
    for frequency, rel_amp, phase in interharmonic_specs:
        if (
            not all(math.isfinite(value) for value in (frequency, rel_amp, phase))
            or frequency <= 0
            or rel_amp < 0
        ):
            raise ValueError(
                "Interharmonic frequencies/phases must be finite and amplitudes nonnegative",
            )
        if math.isclose(
            frequency / f0_hz,
            round(frequency / f0_hz),
            rel_tol=0.0,
            abs_tol=1e-10,
        ):
            raise ValueError(
                "Interharmonics must not be integer multiples of the fundamental",
            )
        if frequency in inter_frequencies:
            raise ValueError("Interharmonic frequencies must be distinct")
        inter_frequencies.add(float(frequency))
        component_frequencies.append(float(frequency))
    if max(component_frequencies) >= fs_hz / 2:
        raise ValueError("Every spectral component must remain below Nyquist")

    phi_fundamental = float(phase0) + 2.0 * np.pi * float(f0_hz) * t
    signal = envelope * np.sin(phi_fundamental)
    for order, rel_amp, phase in harmonic_specs:
        signal += (
            envelope
            * float(rel_amp)
            * np.sin(
                2.0 * np.pi * order * float(f0_hz) * t + float(phase),
            )
        )
    for frequency, rel_amp, phase in interharmonic_specs:
        signal += (
            envelope
            * float(rel_amp)
            * np.sin(
                2.0 * np.pi * float(frequency) * t + float(phase),
            )
        )
    thd = math.sqrt(math.fsum(float(item[1]) ** 2 for item in harmonic_specs))
    truth = pd.DataFrame(
        {
            "t": t,
            "f_true_hz": np.full(n_samples, float(f0_hz)),
            "rocof_true_hz_s": np.zeros(n_samples),
            "phi_true_rad": phi_fundamental,
            "fundamental_amplitude_pu": envelope,
        },
    )
    truth.attrs.update(
        {
            "generator": "generate_distorted_tone",
            "schema_version": "1.0.0",
            "f0_hz": float(f0_hz),
            "harmonics": [
                {
                    "order": order,
                    "frequency_hz": order * float(f0_hz),
                    "relative_amplitude": float(rel_amp),
                    "phase_rad": float(phase),
                }
                for order, rel_amp, phase in harmonic_specs
            ],
            "interharmonics": [
                {
                    "frequency_hz": float(frequency),
                    "relative_amplitude": float(rel_amp),
                    "phase_rad": float(phase),
                }
                for frequency, rel_amp, phase in interharmonic_specs
            ],
            "thd": thd,
            "thd_components": "harmonics only; interharmonics excluded",
            "amplitude_drift_pu_s": float(amplitude_drift_pu_s),
            "fs_hz": float(fs_hz),
            "duration_s": float(duration_s),
            "amplitude_pu": float(amplitude),
            "phase0_rad": float(phase0),
            "seed": seed,
            "truth_scope": "fundamental frequency, RoCoF, phase and amplitude only",
            "noise": None,
        },
    )
    return np.asarray(signal, dtype=float), truth


def inject_noise_and_dc(
    base_signal: ArrayLike,
    truth_df: pd.DataFrame,
    *,
    snr_db: float | None = None,
    dc_offset: float = 0.0,
    color: str = "white",
    seed: int = 0,
    ar1_coefficient: float = 0.9,
) -> tuple[NDArray[np.float64], pd.DataFrame]:
    """Add optional seeded white/pink/AR(1) noise and a DC offset.

    SNR is defined against the demeaned base signal power, before DC offset.
    Colored samples are normalized to the requested finite-record noise RMS,
    so measured input/output SNR is directly reproducible. ``snr_db=None``
    disables noise (including by default); the truth values are copied
    unchanged while a provenance record is added to DataFrame attrs.
    """
    source = np.asarray(base_signal, dtype=float)
    if source.ndim not in (1, 2) or source.shape[0] < 2:
        raise ValueError("base_signal must be a 1D/2D array with at least two samples")
    if not np.all(np.isfinite(source)):
        raise ValueError("base_signal must contain only finite samples")
    if len(truth_df) != source.shape[0]:
        raise ValueError("truth_df must have one row per input sample")
    if not math.isfinite(dc_offset) or not math.isfinite(ar1_coefficient):
        raise ValueError("dc_offset and ar1_coefficient must be finite")
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    if color not in {"white", "pink", "ar1"}:
        raise ValueError("color must be one of: white, pink, ar1")
    if not -1.0 < ar1_coefficient < 1.0:
        raise ValueError("ar1_coefficient must be strictly between -1 and 1")
    if snr_db is not None and not math.isfinite(snr_db):
        raise ValueError("snr_db must be finite or None")
    is_vector = source.ndim == 1
    working = source[:, None] if is_vector else source
    centered = working - np.mean(working, axis=0, keepdims=True)
    signal_power = float(np.mean(centered**2))
    noise = np.zeros_like(working)
    target_noise_rms: float | None = None
    if snr_db is not None:
        if signal_power <= 0:
            raise ValueError("Cannot set SNR for a signal with zero AC power")
        rng = np.random.default_rng(seed)
        raw = rng.normal(size=working.shape)
        if color == "pink":
            frequencies = np.fft.rfftfreq(source.shape[0])
            scale = np.ones_like(frequencies)
            scale[1:] = 1.0 / np.sqrt(frequencies[1:])
            scale[0] = 0.0
            raw = np.fft.irfft(
                np.fft.rfft(raw, axis=0) * scale[:, None],
                n=source.shape[0],
                axis=0,
            )
        elif color == "ar1":
            rho = float(ar1_coefficient)
            innovation_scale = math.sqrt(1.0 - rho**2)
            colored = np.empty_like(raw)
            colored[0] = raw[0]
            for index in range(1, source.shape[0]):
                colored[index] = (
                    rho * colored[index - 1] + innovation_scale * raw[index]
                )
            raw = colored
        raw = raw - np.mean(raw, axis=0, keepdims=True)
        raw_rms = float(np.sqrt(np.mean(raw**2)))
        if raw_rms <= 0:
            raise ValueError("Noise realization has zero RMS")
        target_noise_rms = math.sqrt(signal_power / (10.0 ** (float(snr_db) / 10.0)))
        noise = raw * (target_noise_rms / raw_rms)
    result = working + noise + float(dc_offset)
    if is_vector:
        result = result[:, 0]
    truth = truth_df.copy(deep=True)
    truth.attrs = dict(truth_df.attrs)
    truth.attrs["noise_injection"] = {
        "seed": seed,
        "snr_db": float(snr_db) if snr_db is not None else None,
        "dc_offset": float(dc_offset),
        "color": color,
        "ar1_coefficient": float(ar1_coefficient) if color == "ar1" else None,
        "noise_rms": target_noise_rms,
        "snr_reference": "demeaned base signal power before DC offset",
    }
    return np.asarray(result, dtype=float), truth


def apply_voltage_events(
    base_signal: ArrayLike,
    truth_df: pd.DataFrame,
    *,
    events: Sequence[tuple[float, float, float]],
) -> tuple[NDArray[np.float64], pd.DataFrame, pd.DataFrame]:
    """Apply annotated voltage sags/swells using frame-midpoint overlap.

    Event tuples are `(t_start_s, t_end_s, scale)`. A sample frame is affected
    when its half-open time interval intersects the event interval. Events may
    extend across the signal edges; the returned annotation records clipping.
    Overlapping events are rejected to avoid an unstated scale-combination rule.
    The frequency, phase and RoCoF reference columns are copied unchanged.
    """
    source = np.asarray(base_signal, dtype=float)
    if source.ndim not in (1, 2) or source.shape[0] < 2:
        raise ValueError("base_signal must be a 1D/2D array with at least two samples")
    if len(truth_df) != source.shape[0] or "t" not in truth_df:
        raise ValueError("truth_df must include t and have one row per input sample")
    if not np.all(np.isfinite(source)):
        raise ValueError("base_signal must contain only finite samples")
    t = truth_df["t"].to_numpy(dtype=float)
    differences = np.diff(t)
    if not np.all(np.isfinite(t)) or np.any(differences <= 0):
        raise ValueError("truth timestamps must be finite and strictly increasing")
    dt = float(np.median(differences))
    if not np.allclose(differences, dt, rtol=1e-9, atol=1e-12):
        raise ValueError("voltage events require a uniformly sampled truth grid")
    normalized: list[tuple[float, float, float, int]] = []
    previous_end = -math.inf
    for event_id, (start_s, end_s, scale) in enumerate(events):
        if not all(math.isfinite(value) for value in (start_s, end_s, scale)):
            raise ValueError("event times and scale must be finite")
        if start_s >= end_s or scale <= 0 or math.isclose(scale, 1.0):
            raise ValueError(
                "events need a positive duration and positive non-unit scale",
            )
        if start_s < previous_end:
            raise ValueError("overlapping events require an explicit composition rule")
        normalized.append((float(start_s), float(end_s), float(scale), event_id))
        previous_end = end_s
    frame_start = t - dt / 2.0
    frame_end = t + dt / 2.0
    envelope = np.ones(source.shape[0], dtype=float)
    event_ids = np.full(source.shape[0], -1, dtype=int)
    event_types = np.full(source.shape[0], "", dtype=object)
    annotations: list[dict[str, object]] = []
    for start_s, end_s, scale, event_id in normalized:
        # Sample truth is represented at frame midpoints. Use midpoint
        # membership so adjacent events never claim the same sample.
        active = (t >= start_s) & (t < end_s)
        indices = np.flatnonzero(active)
        if indices.size == 0:
            if end_s <= frame_start[0] or start_s >= frame_end[-1]:
                raise ValueError(f"event {event_id} does not overlap any sample frame")
            nearest = int(np.argmin(np.abs(t - (start_s + end_s) / 2.0)))
            active[nearest] = True
            indices = np.flatnonzero(active)
        envelope[active] = scale
        event_ids[active] = event_id
        event_type = "sag" if scale < 1 else "swell"
        event_types[active] = event_type
        annotations.append(
            {
                "event_id": event_id,
                "type": event_type,
                "t_start_mid": float(t[np.argmin(np.abs(t - start_s))]),
                "t_end_mid": float(t[np.argmin(np.abs(t - end_s))]),
                "t_start_s": start_s,
                "t_end_s": end_s,
                "scale": scale,
                "clipped_start": start_s < frame_start[0],
                "clipped_end": end_s > frame_end[-1],
            },
        )
    scale_shape = (len(envelope),) + (1,) * (source.ndim - 1)
    signal = source * envelope.reshape(scale_shape)
    truth = truth_df.copy(deep=True)
    if "A" in truth:
        truth["A"] = truth["A"].to_numpy(dtype=float) * envelope
    if "fundamental_amplitude_pu" in truth:
        truth["fundamental_amplitude_pu"] = (
            truth["fundamental_amplitude_pu"].to_numpy(dtype=float) * envelope
        )
    truth["event_amplitude_scale"] = envelope
    truth["event_id"] = event_ids
    truth["event_type"] = event_types
    truth.attrs = dict(truth_df.attrs)
    truth.attrs.update(
        {
            "voltage_events": annotations,
            "event_time_convention": "sample-frame midpoint; event applies on interval overlap",
        },
    )
    events_df = pd.DataFrame(
        annotations,
        columns=[
            "event_id",
            "type",
            "t_start_mid",
            "t_end_mid",
            "t_start_s",
            "t_end_s",
            "scale",
            "clipped_start",
            "clipped_end",
        ],
    )
    return np.asarray(signal, dtype=float), truth, events_df
