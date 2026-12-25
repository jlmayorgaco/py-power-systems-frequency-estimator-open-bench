"""Signals, tracks and controls of protocol sequence-226-v1.

A method enters a track with a declared channel access. Contrasts between
methods, or between tracks with unmatched inputs, are refused.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scripts.acquisition282 import hann3c
from scripts.noise225 import noise_record, phase_draw

from openfreqbench.estimators.common.base import estimator_voltage
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.experimental.sequence_frontend import (
    PositiveSequenceFrontEnd,
    clarke,
)
from openfreqbench.experimental.sequence_signals import (
    SequenceEvent,
    SequenceRecord,
    polar,
    sequence_of,
    synthesize,
)

PROTOCOL = Path(__file__).resolve().parents[1] / "docs/next/protocols/sequence226.json"
PROTOCOL_SHA256 = "e255b54a28716a208e5b5ccb66cc573ca110abb9efb5830bffe0dcbddf529193"
CHANNELS = {"phase_a": 1, "abc": 3, "front_end": 3}

Array = NDArray[np.float64]
Mask = NDArray[np.bool_]
Trace = tuple[Array, Mask]
Row = dict[str, Any]


def load_protocol(path: Path = PROTOCOL) -> Row:
    text = path.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest() != PROTOCOL_SHA256:
        raise ValueError("Protocol sequence-226-v1 changed")
    p = json.loads(text)
    if p["calibration_seed"] == p["confirmation_seed"]:
        raise ValueError("Duplicated split seeds")
    return dict(p)


def event(raw: Row) -> SequenceEvent:
    """Turn a protocol case into sequence phasors."""
    if "fault_phases" in raw:
        content = sequence_of(*(polar(*x) for x in raw["fault_phases"]))
    else:
        v0, v1, v2 = (polar(*x) for x in raw["fault_sequence"])
        content = (v0, v1, v2)
    return SequenceEvent(content, raw.get("v2_decay_after_clearing_s"))


def clean_record(
    p: Row,
    case: SequenceEvent,
    nominal: int,
    carrier: str,
    angle: float,
    order: str = "abc",
) -> SequenceRecord:
    """Build the registered record without noise."""
    return synthesize(
        case,
        nominal_hz=nominal,
        ramp_hz_s=p["ramp_hz_s"] if carrier == "ramp" else 0.0,
        clearing_angle=angle,
        order=order,
        undefined_below_pu=p["reference"]["undefined_below_pu"],
        fs_hz=p["fs"],
        samples=p["samples"],
        clearing_s=p["clearing_s"],
    )


def clearing_angle(seed: int, block: int) -> float:
    """Carrier angle at clearing, inside quadrant ``block % 4``."""
    quarter = math.pi / 2
    return block % 4 * quarter + phase_draw([seed, block]) % quarter


def channel_noise(p: Row, seed: int, block: int) -> Array:
    """Independent noise per channel, shared by every record of the block."""
    draws = [
        noise_record("gaussian", p["samples"], [seed, block, ch], snr_db=p["snr_db"])[0]
        for ch in (1, 2, 3)
    ]
    return np.stack(draws, axis=1)


def configuration(p: Row, name: str, nominal: int) -> Row:
    """Default parameters plus the rate, the nominal and declared policies."""
    known = EstimatorRegistry.get(name).default_config()
    config: Row = {"fs": float(p["fs"])}
    if "nominal_hz" in known:
        config["nominal_hz"] = float(nominal)
    return config | p["methods"]["declared_configurations"].get(name, {})


def stream(p: Row, name: str, x: Array, nominal: int) -> Trace:
    """Feed one scalar per update, in order, to a new instance."""
    estimator = EstimatorRegistry.get(name)(config=configuration(p, name, nominal))
    y, valid = np.empty(len(x)), np.empty(len(x), dtype=bool)
    offset = (0.5 - 3000) / p["fs"]
    for k, v in enumerate(x.tolist()):
        out = estimator.update(v, timestamp=k / p["fs"] + offset)
        y[k], valid[k] = out.frequency_hz, out.valid
    return y, valid & np.isfinite(y)


def tracks(
    p: Row,
    abc: Array,
    nominal: int,
    order: str = "abc",
    names: list[str] | None = None,
) -> tuple[dict[tuple[str, str], Trace], list[Row]]:
    """Run every method with its declared access. Failures are kept as rows."""
    front, ready = PositiveSequenceFrontEnd(p["fs"], nominal, order).run(abc)
    traces: dict[tuple[str, str], Trace] = {}
    failures: list[Row] = []
    for track, x, usable in (
        ("phase_a", abc[:, 0], np.ones(len(abc), dtype=bool)),
        ("front_end", front.real, ready),
    ):
        for name in p["methods"]["registered"] if names is None else names:
            try:
                y, valid = stream(p, name, x, nominal)
            except (ArithmeticError, ValueError, np.linalg.LinAlgError) as error:
                failures.append(
                    dict(method=name, track=track, error=type(error).__name__),
                )
                y, valid = np.full(len(x), np.nan), np.zeros(len(x), dtype=bool)
            traces[name, track] = y, valid & usable
        y, valid = hann3c(x, nominal)
        traces["hann3c", track] = y, valid & usable
    traces["hann3c_sv", "abc"] = hann3c(clarke(abc, order), nominal)  # type: ignore[arg-type]
    y, valid = hann3c(front, nominal)  # type: ignore[arg-type]
    traces["hann3c_sv", "front_end"] = y, valid & ready
    return traces, failures


def contrast_kind(a: tuple[str, str], b: tuple[str, str]) -> str:
    """Name a registered track contrast or refuse it."""
    if a[0] != b[0]:
        raise ValueError(f"Withheld: {a[0]} and {b[0]} are different methods")
    if CHANNELS[a[1]] == CHANNELS[b[1]] and a[1] != b[1]:
        return "matched"
    if (a[1], b[1]) == ("front_end", "phase_a"):
        return "front_end"
    raise ValueError(f"Withheld: unregistered contrast {a[1]} minus {b[1]}")


def gate_reference(reference: Array, span: tuple[int, int]) -> Array:
    """Withhold a whole window when any of its reference instants is undefined."""
    window = reference[slice(*span)]
    if np.isfinite(window).all():
        return reference
    return np.full(len(reference), np.nan)


# Independent inverse, for validation only. Real arithmetic, no phasor matrix.


def fit_channels(theta: Array, abc: Array) -> Array:
    """Least-squares cosine and sine amplitudes per channel, shape (2, 3)."""
    basis = np.stack([np.cos(theta), np.sin(theta)], axis=1)
    return np.asarray(np.linalg.lstsq(basis, abc, rcond=None)[0])


def recover(theta: Array, abc: Array) -> tuple[complex, complex, complex, float]:
    """Return ``V0, V1, V2`` and the largest residual of the rebuilt channels.

    The positive sequence is what remains after advancing channel b and
    delaying channel c by one third of a cycle and averaging.
    """
    fit = fit_channels(theta, abc)
    third = 2 * math.pi / 3

    def wave(channel: int, angle: float) -> float:
        p, q = fit[:, channel]
        return float(p * math.cos(angle) + q * math.sin(angle))

    def part(shift: float, angle: float) -> float:
        moved = wave(1, angle + shift) + wave(2, angle - shift)
        return (wave(0, angle) + moved) / 3

    shifts = (0.0, third, -third)
    real = [part(s, 0.0) for s in shifts]
    quad = [part(s, math.pi / 2) for s in shifts]
    worst = 0.0
    for channel, turn in enumerate((0.0, -third, third)):
        angles = (theta, theta + turn, theta - turn)
        rebuilt = sum(
            r * np.cos(x) + q * np.sin(x)
            for r, q, x in zip(real, quad, angles, strict=True)
        )
        worst = max(worst, float(np.abs(rebuilt - abc[:, channel]).max()))
    v0, v1, v2 = (complex(r, -q) for r, q in zip(real, quad, strict=True))
    return v0, v1, v2, worst


FIXTURES: dict[str, tuple[tuple[complex, complex, complex], str]] = {
    # Expected phasors are written out, not computed by the synthesis module.
    "balanced": ((0, 1, 0), "abc"),
    "reversed_channels": ((0, 1, 0), "acb"),
    "negative_only": ((0, 0, 1), "abc"),
    "zero_only": ((1, 0, 0), "abc"),
    "mixed": ((0.1 - 0.2j, 0.8 + 0.1j, -0.3 + 0.25j), "abc"),
    "mixed_swapped": ((0.1 - 0.2j, 0.8 + 0.1j, -0.3 + 0.25j), "acb"),
}


def fixtures(p: Row) -> list[Row]:
    """Recover known phasors. A channel swap must exchange V1 and V2."""
    rows = []
    span = slice(3000, 6000)
    for nominal in p["nominal_hz"]:
        for name, (content, order) in FIXTURES.items():
            record = clean_record(
                p,
                SequenceEvent(content),
                nominal,
                "tone",
                0.7,
                order,
            )
            t = (np.arange(3000) + 0.5) / 10_000 - 0.3
            theta = 0.7 + 2 * math.pi * nominal * t
            *found, residual = recover(theta, record.abc[span])
            v0, v1, v2 = content
            expected = (v0, v2, v1) if order == "acb" else (v0, v1, v2)
            error = max(abs(x - y) for x, y in zip(found, expected, strict=True))
            rows.append(
                dict(
                    nominal_hz=nominal,
                    fixture=name,
                    order=order,
                    **{
                        f"v{i}_{axis}": getattr(z, axis)
                        for i, z in enumerate(found)
                        for axis in ("real", "imag")
                    },
                    passed=max(error, residual) <= p["fixture_tolerance_pu"],
                ),
            )
    return rows


def suitability(p: Row) -> list[Row]:
    """Apply the registered gate and declare the access of all methods."""
    rows = []
    for name in EstimatorRegistry.list_names():
        cls = EstimatorRegistry.get(name)
        row: Row = dict(
            method=name,
            is_three_phase=cls.SPEC.is_three_phase,
            channels_read=3 if cls.SPEC.is_three_phase else 1,
        )
        if "f4_data_driven" in cls.__module__ or name == "Baseline_Passthrough":
            reason = "constant" if name == "Baseline_Passthrough" else "data_driven"
            rows.append(row | dict(enters=False, reason=reason))
            continue
        good = True
        for nominal in p["nominal_hz"]:
            tone = clean_record(p, SequenceEvent((0, 1, 0)), nominal, "tone", 0.7)
            probe = cls(config=configuration(p, name, nominal))
            y, valid = stream(p, name, estimator_voltage(probe, tone.abc), nominal)
            keep = np.r_[2800:3000, 8000:9000]
            worst = float(np.abs(y[keep] - nominal).max())
            share = float(valid[keep].mean())
            row |= {f"error_{nominal}_hz": worst, f"valid_{nominal}": share}
            good &= worst <= 0.5 and share >= 0.95
        rows.append(row | dict(enters=good, reason="" if good else "gate"))
    return rows
