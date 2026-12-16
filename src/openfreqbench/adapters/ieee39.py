"""Import IEEE39 event traces without conflating ANDES with synthetic fallback."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import csv
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.identity import digest

SourceMode = Literal["andes_dynamic", "synthetic_fallback"]


@dataclass(frozen=True)
class IEEE39EventSpec:
    event_id: str
    event_type: str
    description: str
    event_time_s: float
    severity: str


IEEE39_EVENTS = (
    IEEE39EventSpec(
        "IEEE39_FAULT_3PH_CLEAR",
        "three_phase_fault",
        "Three-phase fault with clearing in a critical corridor.",
        1.0,
        "severe",
    ),
    IEEE39EventSpec(
        "IEEE39_LOSS_OF_GENERATION",
        "generation_trip",
        "Abrupt generator outage causing frequency imbalance.",
        1.2,
        "severe",
    ),
    IEEE39EventSpec(
        "IEEE39_SEVERE_LOAD_STEP",
        "load_step",
        "Large load increase to stress primary frequency response.",
        1.4,
        "severe",
    ),
    IEEE39EventSpec(
        "IEEE39_N1_CRITICAL",
        "n_minus_1_contingency",
        "Critical line contingency with transient electromechanical oscillation.",
        1.1,
        "severe",
    ),
)
_EVENT_BY_ID = {event.event_id: event for event in IEEE39_EVENTS}


@dataclass(frozen=True)
class IEEE39Capture:
    event: IEEE39EventSpec
    seed: int
    network: str
    network_version: str | None
    source_mode: SourceMode
    source_failure_reason: str | None
    time_s: NDArray[np.float64]
    fs_hz: float
    frequency_hz: NDArray[np.float64] | None
    frequency_valid: NDArray[np.bool_] | None
    frequency_scope: str | None
    rocof_hz_s: NDArray[np.float64] | None
    rocof_valid: NDArray[np.bool_] | None
    voltage_pu: NDArray[np.float64] | None
    voltage_valid: NDArray[np.bool_] | None
    event_buses: tuple[str, ...]
    frequency_buses: tuple[str, ...]
    identity_sha256: str
    capture_sha256: str

    @property
    def available_variables(self) -> tuple[str, ...]:
        variables = ["time_s"]
        if self.frequency_hz is not None:
            variables.append("frequency_hz")
        if self.rocof_hz_s is not None:
            variables.append("rocof_hz_s")
        if self.voltage_pu is not None:
            variables.append("voltage_pu")
        return tuple(variables)

    @property
    def evaluation_capable_for_voltage_estimators(self) -> bool:
        return self.voltage_pu is not None and self.voltage_valid is not None


def _optional_series(
    rows: list[dict[str, str]],
    key: str,
) -> tuple[NDArray[np.float64] | None, NDArray[np.bool_] | None]:
    if not rows or key not in rows[0]:
        return None, None
    values = []
    for row in rows:
        token = (row.get(key) or "").strip()
        try:
            values.append(float(token) if token else float("nan"))
        except ValueError as exc:
            raise ValueError(f"Non-numeric value in {key}") from exc
    array = np.asarray(values, dtype=np.float64)
    return array, np.isfinite(array)


def load_ieee39_capture(path: Path, metadata: Mapping[str, Any]) -> IEEE39Capture:
    """Read local CSV plus its explicit manifest metadata; never infer voltage."""
    path = Path(path)
    required = ("event_id", "event_type", "seed", "network", "source_mode", "fs_hz")
    missing = [key for key in required if key not in metadata]
    if missing:
        raise ValueError(f"Missing IEEE39 metadata: {', '.join(missing)}")
    event = _EVENT_BY_ID.get(str(metadata["event_id"]))
    if event is None or metadata["event_type"] != event.event_type:
        raise ValueError("Unknown or inconsistent IEEE39 event identity")
    if (
        "event_time_s" in metadata
        and float(metadata["event_time_s"]) != event.event_time_s
    ):
        raise ValueError("IEEE39 event time conflicts with registered event definition")
    if metadata["network"] != "IEEE39":
        raise ValueError("Expected IEEE39 network identity")
    if type(metadata["seed"]) is not int or metadata["seed"] < 0:
        raise ValueError("Expected nonnegative integer IEEE39 seed")
    source_mode = metadata["source_mode"]
    if source_mode not in ("andes_dynamic", "synthetic_fallback"):
        raise ValueError("Unsupported IEEE39 source mode")
    fs_hz = float(metadata["fs_hz"])
    if not math.isfinite(fs_hz) or fs_hz <= 0:
        raise ValueError("fs_hz must be finite and positive")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or "time_s" not in reader.fieldnames:
            raise ValueError("IEEE39 CSV requires a time_s column")
        rows = list(reader)
    if len(rows) < 2:
        raise ValueError("IEEE39 capture requires at least two samples")
    for row in rows:
        for key in ("event_id", "event_type", "source_mode"):
            if row.get(key) and row[key] != str(metadata[key]):
                raise ValueError(f"CSV and metadata disagree for {key}")
    try:
        time_s = np.asarray([float(row["time_s"]) for row in rows], dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError("IEEE39 time_s must be numeric") from exc
    steps = np.diff(time_s)
    if not np.isfinite(time_s).all() or np.any(steps <= 0):
        raise ValueError("IEEE39 timestamps must be finite and strictly increasing")
    if not np.allclose(steps, 1.0 / fs_hz, rtol=1e-5, atol=1e-12):
        raise ValueError("IEEE39 timestamps disagree with fs_hz")
    frequency, frequency_valid = _optional_series(rows, "frequency_hz")
    rocof, rocof_valid = _optional_series(rows, "rocof_hz_s")
    voltage, voltage_valid = _optional_series(rows, "voltage_pu")
    for series, mask, name in (
        (frequency, frequency_valid, "frequency_hz"),
        (rocof, rocof_valid, "rocof_hz_s"),
        (voltage, voltage_valid, "voltage_pu"),
    ):
        if series is not None and (series.shape != time_s.shape or mask is None):
            raise ValueError(f"Invalid {name} vector")
    for array in (
        time_s,
        frequency,
        frequency_valid,
        rocof,
        rocof_valid,
        voltage,
        voltage_valid,
    ):
        if array is not None:
            array.setflags(write=False)
    capture_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    event_buses = tuple(str(value) for value in (metadata.get("event_buses") or ()))
    frequency_buses = tuple(
        str(value) for value in (metadata.get("frequency_buses") or ())
    )
    identity = digest(
        {
            "event": event.event_id,
            "seed": metadata["seed"],
            "network": metadata["network"],
            "network_version": metadata.get("network_version"),
            "source_mode": source_mode,
            "source_failure_reason": metadata.get("source_failure_reason"),
            "capture_sha256": capture_hash,
            "event_buses": event_buses,
            "frequency_buses": frequency_buses,
        },
    )
    frequency_scope = metadata.get("frequency_scope")
    if frequency is not None and frequency_scope is None:
        frequency_scope = (
            "synthetic model frequency"
            if source_mode == "synthetic_fallback"
            else "bus-frequency aggregate"
        )
    return IEEE39Capture(
        event,
        metadata["seed"],
        metadata["network"],
        metadata.get("network_version"),
        source_mode,
        metadata.get("source_failure_reason"),
        time_s,
        fs_hz,
        frequency,
        frequency_valid,
        frequency_scope,
        rocof,
        rocof_valid,
        voltage,
        voltage_valid,
        event_buses,
        frequency_buses,
        identity,
        capture_hash,
    )


def partition_sources(
    captures: Iterable[IEEE39Capture],
) -> dict[SourceMode, tuple[IEEE39Capture, ...]]:
    """Keep dynamic simulations and synthetic substitutes in separate cohorts."""
    groups: dict[SourceMode, list[IEEE39Capture]] = {
        "andes_dynamic": [],
        "synthetic_fallback": [],
    }
    for capture in captures:
        groups[capture.source_mode].append(capture)
    return {source: tuple(items) for source, items in groups.items()}


def require_voltage_samples(
    capture: IEEE39Capture,
    method_id: str,
) -> NDArray[np.float64]:
    """A frequency-only trace cannot be passed to a voltage-input estimator."""
    if capture.voltage_pu is None or capture.voltage_valid is None:
        raise ValueError(
            f"{method_id} requires voltage_pu samples; IEEE39 capture only has "
            f"{', '.join(capture.available_variables)}",
        )
    return capture.voltage_pu
