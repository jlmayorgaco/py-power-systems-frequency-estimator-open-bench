"""Physical records at the offline simulator boundary."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import numpy as np
from numpy.typing import NDArray


class Domain(str, Enum):
    ANALYTICAL = "analytical"
    ABC = "abc"
    RECONSTRUCTED = "reconstructed"
    PHASOR = "phasor"
    PMU = "pmu"
    MEASUREMENT = "measurement"


class ReferenceKind(str, Enum):
    INDEPENDENT = "independent"
    ANALYTICAL = "analytical"
    PROXY = "proxy"
    ABSENT = "absent"


@dataclass(frozen=True)
class PhysicalMetadata:
    domain: Domain
    unit: str
    phase_convention: str
    magnitude: str
    pu_base: float | None
    source_revision: str
    source_sha256: str
    bus_id: str
    channels: tuple[str, ...]
    clock: str
    nominal_hz: float
    event_times_s: tuple[float, ...]
    solver_step_s: float | None
    output_cadence_s: float
    resampling: str
    uncertainty: str
    origin: str
    reference_kind: ReferenceKind
    reference_source: str | None
    transformations: tuple[str, ...]
    reference_from_estimated_phase: bool = False
    schema: str = "ofb-physical-v1"


@dataclass
class PhysicalRecord:
    metadata: PhysicalMetadata
    time: NDArray[Any]
    values: NDArray[Any]
    reference: NDArray[Any] | None = None
    valid: NDArray[Any] | None = None
    reference_time: NDArray[Any] | None = None


def validate(record: PhysicalRecord) -> None:
    m = record.metadata
    if any(
        np.ma.isMaskedArray(a)
        for a in (
            record.time,
            record.values,
            record.reference,
            record.valid,
            record.reference_time,
        )
    ):
        raise ValueError("Use the explicit physical validity mask")
    if not isinstance(m.domain, Domain) or not isinstance(
        m.reference_kind,
        ReferenceKind,
    ):
        raise ValueError("Unknown physical domain or reference kind")
    if m.schema != "ofb-physical-v1" or m.unit not in ("V", "pu"):
        raise ValueError("Unsupported schema or voltage unit")
    if m.phase_convention not in ("cosine_abc", "sine_abc", "cosine_acb", "sine_acb"):
        raise ValueError("Unknown phase convention")
    if m.magnitude not in ("instantaneous", "rms", "peak"):
        raise ValueError("Unknown magnitude convention")
    if m.unit == "pu" and (
        m.pu_base is None or not np.isfinite(m.pu_base) or m.pu_base <= 0
    ):
        raise ValueError("Per-unit voltage requires a positive base in volts")
    if m.unit == "V" and m.pu_base is not None:
        raise ValueError("Voltage in volts must not declare a per-unit base")
    if (
        not re.fullmatch(r"[0-9a-f]{64}", m.source_sha256)
        or not m.source_revision
        or not m.bus_id
    ):
        raise ValueError("Source revision, SHA-256 and bus are required")
    if not m.channels or len(set(m.channels)) != len(m.channels) or not all(m.channels):
        raise ValueError("Distinct channel IDs required")
    if m.clock not in ("seconds_from_start", "utc_unix_seconds", "device_seconds"):
        raise ValueError("Unknown clock")
    if m.origin not in ("synthetic", "measured"):
        raise ValueError("Unknown origin")
    if (m.domain == Domain.MEASUREMENT) != (m.origin == "measured"):
        raise ValueError("Measured and synthetic domains cannot be mixed")
    if m.domain in (Domain.ABC, Domain.RECONSTRUCTED) and len(m.channels) != 3:
        raise ValueError("abc voltage requires three channels")
    if (
        m.domain in (Domain.ABC, Domain.RECONSTRUCTED, Domain.ANALYTICAL)
        and m.magnitude != "instantaneous"
    ):
        raise ValueError("Waveforms require instantaneous magnitude")
    if m.domain in (Domain.PHASOR, Domain.PMU) and m.magnitude == "instantaneous":
        raise ValueError("Phasor magnitude must be RMS or peak")
    if m.domain == Domain.RECONSTRUCTED and not m.transformations:
        raise ValueError("Reconstruction requires a transformation chain")
    if not m.resampling or not m.uncertainty:
        raise ValueError("Declare resampling and uncertainty")
    for x in (m.nominal_hz, m.output_cadence_s):
        if not np.isfinite(x) or x <= 0:
            raise ValueError("Positive finite frequency and cadence required")
    if m.solver_step_s is not None and (
        not np.isfinite(m.solver_step_s) or m.solver_step_s <= 0
    ):
        raise ValueError("Invalid solver step")
    t, v = record.time, record.values
    if t.dtype.kind != "f" or t.ndim != 1 or len(t) < 2 or not np.isfinite(t).all():
        raise ValueError("Expected finite floating time axis")
    dt = np.diff(t)
    if np.any(dt <= 0):
        raise ValueError("Timestamps must strictly increase")
    # Explicit gaps are allowed on the declared clock grid.
    ticks = dt / m.output_cadence_s
    rounded = np.rint(ticks)
    if (
        not np.isfinite(ticks).all()
        or np.any(rounded < 1)
        or not np.allclose(ticks, rounded, atol=1e-4, rtol=0)
    ):
        raise ValueError("Time axis is off the declared cadence")
    if not np.isfinite(m.event_times_s).all():
        raise ValueError("Invalid event times")
    if (
        v.shape != (len(t), len(m.channels))
        or v.dtype.kind not in "fci"
        or not np.isfinite(v).all()
    ):
        raise ValueError("Invalid voltage/phasor array")
    if m.domain in (Domain.PHASOR, Domain.PMU) and v.dtype.kind != "c":
        raise ValueError("Phasors require complex values")
    if (
        m.domain in (Domain.ANALYTICAL, Domain.ABC, Domain.RECONSTRUCTED)
        and v.dtype.kind == "c"
    ):
        raise ValueError("Instantaneous voltage must be real")
    if record.valid is not None and (
        record.valid.shape != t.shape or record.valid.dtype.kind != "b"
    ):
        raise ValueError("Invalid validity mask")
    if m.reference_kind == ReferenceKind.ABSENT:
        if (
            record.reference is not None
            or record.reference_time is not None
            or m.reference_source is not None
        ):
            raise ValueError("Absent reference must have no values or source")
    else:
        ref = record.reference
        if (
            not isinstance(m.reference_source, str)
            or not m.reference_source.strip()
            or ref is None
            or ref.shape != t.shape
            or ref.dtype.kind not in "fi"
        ):
            raise ValueError("Reference requires source and aligned frequency values")
        if record.reference_time is None or not np.array_equal(
            record.reference_time,
            t,
        ):
            raise ValueError("Reference clock must match input exactly")
        valid = (
            record.valid if record.valid is not None else np.ones(t.shape, dtype=bool)
        )
        if not np.isfinite(ref[valid]).all():
            raise ValueError("Valid reference samples must be finite")
        if m.reference_kind == ReferenceKind.INDEPENDENT and (
            m.reference_from_estimated_phase
            or m.reference_source.strip().lower() == m.source_sha256
        ):
            raise ValueError(
                "Input-derived phase cannot establish independent accuracy",
            )


def comparison_kind(record: PhysicalRecord) -> str:
    validate(record)
    kind = record.metadata.reference_kind
    if kind == ReferenceKind.ABSENT:
        return "none"
    if kind == ReferenceKind.PROXY or record.metadata.reference_from_estimated_phase:
        return "agreement"
    return "accuracy" if kind == ReferenceKind.INDEPENDENT else "target_error"


def _digest(metadata: dict[str, Any], arrays: dict[str, NDArray[Any]]) -> str:
    h = hashlib.sha256(
        json.dumps(
            metadata,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode(),
    )
    for name, a in sorted(arrays.items()):
        h.update(name.encode())
        h.update(a.dtype.str.encode())
        h.update(str(a.shape).encode())
        h.update(a.tobytes(order="C"))
    return h.hexdigest()


def save_record(path: Path, record: PhysicalRecord) -> str:
    validate(record)
    meta = asdict(record.metadata)
    arrays = {
        name: value
        for name in ("time", "values", "reference", "valid", "reference_time")
        if (value := getattr(record, name)) is not None
    }
    digest = _digest(meta, arrays)
    with Path(path).open("xb") as stream:
        np.savez_compressed(
            stream,
            metadata=np.array(json.dumps(meta)),
            digest=np.array(digest),
            **arrays,
        )
    return digest


def load_record(path: Path) -> PhysicalRecord:
    with np.load(path, allow_pickle=False) as archive:
        if not {"metadata", "digest", "time", "values"} <= set(archive.files) or set(
            archive.files,
        ) - {
            "metadata",
            "digest",
            "time",
            "values",
            "reference",
            "valid",
            "reference_time",
        }:
            raise ValueError("Unexpected physical archive members")
        meta = json.loads(str(archive["metadata"]))
        arrays = {
            key: archive[key]
            for key in archive.files
            if key not in ("metadata", "digest")
        }
        if _digest(meta, arrays) != str(archive["digest"]):
            raise ValueError("Physical record digest mismatch")
    meta["domain"] = Domain(meta["domain"])
    meta["reference_kind"] = ReferenceKind(meta["reference_kind"])
    for key in ("channels", "event_times_s", "transformations"):
        meta[key] = tuple(meta[key])
    record = PhysicalRecord(PhysicalMetadata(**meta), **arrays)
    validate(record)
    return record


def score_frequency(
    record: PhysicalRecord,
    time: NDArray[Any],
    estimates: NDArray[Any],
    *,
    comparison: str,
    valid: NDArray[Any] | None = None,
) -> dict[str, float | int | str]:
    """Score aligned estimates only under the declared reference claim."""
    allowed = comparison_kind(record)
    if comparison != allowed or allowed == "none":
        raise ValueError("Requested comparison is unsupported by reference provenance")
    if np.ma.isMaskedArray(time) or np.ma.isMaskedArray(valid):
        raise ValueError("Expected an unmasked clock and explicit validity bits")
    if not np.array_equal(time, record.time) or estimates.shape != record.time.shape:
        raise ValueError("Estimates must share the input clock")
    if estimates.dtype.kind not in "fi" or np.ma.isMaskedArray(estimates):
        raise ValueError("Expected real unmasked estimates")
    mask = np.isfinite(estimates)
    if valid is not None:
        if valid.shape != mask.shape or valid.dtype.kind != "b":
            raise ValueError("Invalid estimate mask")
        mask &= valid
    if record.valid is not None:
        mask &= record.valid
    if not mask.any() or record.reference is None:
        raise ValueError("No available reference comparisons")
    for values in (estimates, record.reference):
        if values.dtype.kind == "i" and values.dtype.itemsize >= 8:
            chosen = values[mask]
            if np.any(chosen > 2**53) or np.any(chosen < -(2**53)):
                raise ValueError("Integer frequency exceeds exact float64 range")
    # Promote before subtraction. Integer squares can wrap even on 20 Hz
    # differences. Scale by the peak to avoid overflow in the mean square.
    with np.errstate(over="raise", invalid="raise"):
        try:
            error = estimates[mask].astype(np.float64) - record.reference[mask].astype(
                np.float64,
            )
        except FloatingPointError as exc:
            raise ValueError("Frequency difference outside float64 range") from exc
    peak = float(np.max(np.abs(error)))
    rmse = peak * float(np.sqrt(np.mean((error / peak) ** 2))) if peak else 0.0
    return dict(
        comparison=allowed,
        n=int(mask.sum()),
        rmse_hz=rmse,
    )


def _numeric_scalar(value: Any) -> float | int:
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.integer):
        return int(value)
    raise TypeError("Unsupported physical metadata")


def frequency_report(
    record: PhysicalRecord,
    time: NDArray[Any],
    estimates: NDArray[Any],
    *,
    comparison: str,
    valid: NDArray[Any] | None = None,
    simulator_elapsed_s: float | None = None,
    estimator_elapsed_s: float | None = None,
) -> dict[str, Any]:
    """Keep input provenance and separately measured wall times with a score."""
    for elapsed in (simulator_elapsed_s, estimator_elapsed_s):
        if elapsed is not None and (
            isinstance(elapsed, bool)
            or not isinstance(elapsed, int | float)
            or elapsed > float(np.finfo(float).max)
            or elapsed < 0
            or not np.isfinite(float(elapsed))
        ):
            raise ValueError("Elapsed time must be finite and nonnegative")
    score = score_frequency(record, time, estimates, comparison=comparison, valid=valid)
    return {
        "schema": "ofb-physical-score-v1",
        "input": json.loads(
            json.dumps(
                asdict(record.metadata),
                default=_numeric_scalar,
                allow_nan=False,
            ),
        ),
        "expected": int(record.time.size),
        "score": score,
        "simulator_elapsed_s": simulator_elapsed_s,
        "estimator_elapsed_s": estimator_elapsed_s,
    }
