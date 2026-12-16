"""Offline comparison against a separately declared frequency record."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from enum import Enum
import hashlib
import math
import re
import struct
from typing import Any

import numpy as np

from openfreqbench.application.field import phase_estimates, residual_stats

_NS = 1_000_000_000


class RecordKind(str, Enum):
    SIMULATED = "simulated"
    SETPOINT = "setpoint"
    LABORATORY = "laboratory"
    FIELD = "field"


@dataclass(frozen=True, slots=True)
class ReferenceProtocol:
    """Declarations for two synchronized instruments or simulation channels."""

    nominal_hz: int
    report_rate_hz: int
    reference_rate_hz: int
    kind: RecordKind
    phase_source: str
    reference_source: str
    time_base: str
    uncertainty_mhz: float | None

    def __post_init__(self) -> None:
        if self.nominal_hz not in (50, 60):
            raise ValueError("Nominal frequency must be 50 or 60 Hz")
        for rate in (self.report_rate_hz, self.reference_rate_hz):
            if type(rate) is not int or not 1 <= rate <= _NS:
                raise ValueError("Rates must be positive integer Hz resolvable in ns")
        if not isinstance(self.kind, RecordKind):
            raise ValueError(
                "Expected simulated, setpoint, laboratory or field records",
            )
        for label in (self.phase_source, self.reference_source, self.time_base):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}", label):
                raise ValueError("Use public source and time-base IDs, e.g. trigger-1")
        if self.phase_source.casefold() == self.reference_source.casefold():
            raise ValueError("Declare distinct phase and reference sources")
        u = self.uncertainty_mhz
        if u is None:
            if self.kind not in (RecordKind.FIELD, RecordKind.SETPOINT):
                raise ValueError("Declare --uncertainty-mhz for this record kind")
        elif (
            not math.isfinite(u)
            or u < 0
            or (u == 0 and self.kind != RecordKind.SIMULATED)
        ):
            raise ValueError(
                "Expected finite positive uncertainty (zero allowed in simulation)",
            )


@dataclass(frozen=True, slots=True)
class PhaseSample:
    time_ns: int
    angle_deg: float

    def __post_init__(self) -> None:
        if not -180 <= self.angle_deg <= 180:
            raise ValueError("Expected a finite voltage angle in [-180, 180] degrees")


@dataclass(frozen=True, slots=True)
class ReferenceSample:
    time_ns: int
    frequency_hz: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.frequency_hz) or self.frequency_hz <= 0:
            raise ValueError("Expected a finite positive frequency in Hz")


def _ticks(
    samples: Sequence[PhaseSample | ReferenceSample],
    rate: int,
    source: str,
) -> list[int]:
    """Recover integer grid indices without accumulating fractional-period drift."""
    ticks: list[int] = []
    for row, sample in enumerate(samples, start=2):
        if type(sample.time_ns) is not int or sample.time_ns < 0:
            raise ValueError(
                f"{source} row {row}: expected nonnegative integer time_ns",
            )
        elapsed = (sample.time_ns - samples[0].time_ns) * rate
        tick = (elapsed + _NS // 2) // _NS
        if 2 * abs(elapsed - tick * _NS) > rate:
            raise ValueError(f"{source} row {row}: timestamp off the {rate} Hz grid")
        if ticks and tick <= ticks[-1]:
            raise ValueError(f"{source} row {row}: timestamps must strictly increase")
        ticks.append(tick)
    return ticks


def _predictions(
    phase: Sequence[PhaseSample],
    ticks: Sequence[int],
    nominal_hz: int,
    rate: int,
) -> Iterator[tuple[int, float, float]]:
    """Yield the left central tick and both predictions without access to truth."""
    for i in range(len(phase) - 5):
        if ticks[i + 5] - ticks[i] != 5:
            continue
        increment, slope = phase_estimates(
            [p.angle_deg for p in phase[i : i + 6]],
            nominal_hz=nominal_hz,
            report_rate_hz=rate,
        )
        yield ticks[i + 2], increment, slope


def score_reference(
    phase: Sequence[PhaseSample],
    reference: Sequence[ReferenceSample],
    protocol: ReferenceProtocol,
) -> dict[str, Any]:
    """Compare phase estimates and independent frequency on common support.

    Parameters
    ----------
    phase, reference
        Ordered records on separate regular grids, in nanoseconds from one origin.
        Missing grid points are allowed. Neither stream is shifted to improve fit.
    protocol
        Rate, nominal frequency, origin, provenance and uncertainty declarations.

    Returns
    -------
    dict
        Aggregate signed and absolute differences in mHz and exclusion counts.
        Malformed timing, ambiguous phase or no common midpoint raises ValueError.
    """
    if len(phase) < 6 or len(reference) < 2:
        raise ValueError("Need six phase reports and at least two reference samples")
    rate = protocol.report_rate_hz
    ref_rate = protocol.reference_rate_hz
    ticks = _ticks(phase, rate, "Phase")
    ref_ticks = _ticks(reference, ref_rate, "Reference")
    if len(phase) == len(reference) and all(
        p.time_ns == r.time_ns and p.angle_deg == r.frequency_hz
        for p, r in zip(phase, reference, strict=True)
    ):
        raise ValueError("Identical numeric records cannot establish independence")

    values = {
        tick: r.frequency_hz for tick, r in zip(ref_ticks, reference, strict=True)
    }
    origin_delta_ns = phase[0].time_ns - reference[0].time_ns
    increment_errors: list[float] = []
    slope_errors: list[float] = []
    predictions = hashlib.sha256()
    phase_gaps = ticks[-1] - 4
    outside = reference_gaps = interpolated = 0
    for tick, increment, slope in _predictions(phase, ticks, protocol.nominal_hz, rate):
        phase_gaps -= 1
        predictions.update(struct.pack(">dd", increment, slope))
        # Map the physical midpoint (tick + 1/2) / rate to the reference grid.
        # Integer arithmetic preserves exact matches even at 60 fps and large epochs.
        numerator = (2 * rate * origin_delta_ns + (2 * tick + 1) * _NS) * ref_rate
        denominator = 2 * rate * _NS
        left, remainder = divmod(numerator, denominator)
        right = left + int(remainder != 0)
        if left < 0 or right > ref_ticks[-1]:
            outside += 1
            continue
        if left not in values or right not in values:
            reference_gaps += 1
            continue
        target = values[left]
        if remainder:
            interpolated += 1
            target += (values[right] - target) * (remainder / denominator)
        increment_errors.append(increment - target)
        slope_errors.append(slope - target)

    pairs = len(increment_errors)
    if not pairs:
        raise ValueError(
            "No common midpoint with six consecutive reports and reference support",
        )
    with np.errstate(over="raise", invalid="raise"):
        methods = {
            "increment": {
                "count": pairs,
                **residual_stats(increment_errors, 500 / rate),
            },
            "slope5": {"count": pairs, **residual_stats(slope_errors, 2500 / rate)},
        }
    return {
        "schema": "ofb-reference-v1",
        **asdict(protocol),
        "kind": protocol.kind.value,
        "interpretation": {
            RecordKind.SIMULATED: "Simulated control only.",
            RecordKind.SETPOINT: (
                "Programmed source comparison only. No calibration or traceability claim."
            ),
            RecordKind.LABORATORY: "Laboratory comparison with declared uncertainty only.",
            RecordKind.FIELD: "Inter-instrument agreement only. Sites may differ. No accuracy claim.",
        }[protocol.kind],
        "limitations": "Independence and synchronization are declared. No calibration or compliance claim.",
        "difference": "estimate minus reference (mHz)",
        "frames": len(phase),
        "reference_frames": len(reference),
        "missing_frames": ticks[-1] + 1 - len(phase),
        "missing_reference_frames": ref_ticks[-1] + 1 - len(reference),
        "boundary_midpoints": 4,
        "phase_gap_excluded_midpoints": phase_gaps,
        "outside_reference_midpoints": outside,
        "reference_gap_excluded_midpoints": reference_gaps,
        "interpolated_pairs": interpolated,
        "pairs": pairs,
        "estimates_sha256": predictions.hexdigest(),
        "methods": methods,
    }
