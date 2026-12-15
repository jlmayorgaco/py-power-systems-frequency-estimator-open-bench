"""Local, non-publishable playback of measured CSV and ASCII COMTRADE captures."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import cast

import numpy as np
from numpy.typing import DTypeLike, NDArray


@dataclass(frozen=True)
class CapturePlayback:
    capture_id: str
    source_format: str
    channel: str
    base_voltage_v: float
    fs_hz: float
    time_s: NDArray[np.float64]
    voltage_pu: NDArray[np.float64]
    valid: NDArray[np.bool_]
    segment_s: tuple[float, float]
    reference_hz: NDArray[np.float64] | None = None
    reference_valid: NDArray[np.bool_] | None = None
    reference_source: str | None = None
    can_publish: bool = False
    restrictions: tuple[str, ...] = ("local playback only", "no automatic publication")


@dataclass(frozen=True)
class AccuracyReport:
    rmse_hz: float | None
    tve_percent: float | None
    valid_frequency_samples: int
    valid_phasor_samples: int


@dataclass(frozen=True)
class RelativeComparison:
    capture_id: str
    label: str
    difference_hz: NDArray[np.float64]
    valid: NDArray[np.bool_]
    coverage: int


@dataclass(frozen=True)
class InstrumentOutput:
    capture_id: str
    instrument_id: str
    time_s: NDArray[np.float64]
    frequency_hz: NDArray[np.float64]
    valid: NDArray[np.bool_]


def _readonly(
    values: object,
    *,
    dtype: DTypeLike | None = None,
) -> NDArray[np.generic]:
    result = np.array(values, dtype=dtype, copy=True)
    result.setflags(write=False)
    return result


def _segment(
    time_s: NDArray[np.float64],
    voltage: NDArray[np.float64],
    valid: NDArray[np.bool_],
    segment_s: tuple[float, float] | None,
    reference: NDArray[np.float64] | None = None,
) -> tuple[
    NDArray[np.float64],
    NDArray[np.float64],
    NDArray[np.bool_],
    NDArray[np.float64] | None,
    tuple[float, float],
]:
    if segment_s is None:
        start, stop = float(time_s[0]), float(time_s[-1])
    else:
        start, stop = map(float, segment_s)
    if not np.isfinite([start, stop]).all() or stop <= start:
        raise ValueError("Expected a finite nonempty segment interval")
    selected = (time_s >= start) & (time_s <= stop)
    if np.count_nonzero(selected) < 2:
        raise ValueError("Segment must contain at least two samples")
    t = time_s[selected]
    v = voltage[selected]
    mask = valid[selected]
    ref = None if reference is None else reference[selected]
    # Keep the capture clock origin as an explicit segment offset in segment_s.
    t = t - t[0]
    return t, v, mask, ref, (start, stop)


def _make_playback(
    *,
    capture_id: str,
    source_format: str,
    channel: str,
    base_voltage_v: float,
    source_time_s: object,
    voltage_v: object,
    reference_hz: object | None = None,
    reference_source: str | None = None,
    segment_s: tuple[float, float] | None = None,
) -> CapturePlayback:
    if not np.isfinite(base_voltage_v) or base_voltage_v <= 0:
        raise ValueError("base_voltage_v must be finite and positive")
    t = np.asarray(source_time_s, dtype=np.float64)
    volts = np.asarray(voltage_v, dtype=np.float64)
    if t.ndim != 1 or volts.shape != t.shape or t.size < 2 or not np.isfinite(t).all():
        raise ValueError("Expected matching voltage and finite timestamp vectors")
    delta = np.diff(t)
    if np.any(delta <= 0):
        raise ValueError("Capture timestamps must be strictly increasing")
    step = float(np.median(delta))
    if not np.allclose(delta, step, rtol=1e-6, atol=1e-12):
        raise ValueError("Capture timestamps must be uniformly sampled")
    valid = np.isfinite(volts)
    reference = (
        None if reference_hz is None else np.asarray(reference_hz, dtype=np.float64)
    )
    if reference is not None and reference.shape != t.shape:
        raise ValueError("Frequency reference must match capture timestamps")
    t, volts, valid, reference, selected_segment = _segment(
        t,
        volts,
        valid,
        segment_s,
        reference,
    )
    ref_valid = None if reference is None else np.isfinite(reference)
    return CapturePlayback(
        capture_id,
        source_format,
        channel,
        float(base_voltage_v),
        1.0 / step,
        cast(NDArray[np.float64], _readonly(t, dtype=np.float64)),
        cast(NDArray[np.float64], _readonly(volts / base_voltage_v, dtype=np.float64)),
        cast(NDArray[np.bool_], _readonly(valid, dtype=bool)),
        selected_segment,
        (
            None
            if reference is None
            else cast(NDArray[np.float64], _readonly(reference, dtype=np.float64))
        ),
        (
            None
            if ref_valid is None
            else cast(NDArray[np.bool_], _readonly(ref_valid, dtype=bool))
        ),
        reference_source if reference is not None else None,
    )


def load_csv_capture(
    path: Path,
    *,
    time_column: str,
    voltage_column: str,
    base_voltage_v: float,
    reference_frequency_column: str | None = None,
    reference_source: str | None = None,
    segment_s: tuple[float, float] | None = None,
) -> CapturePlayback:
    """Load headered CSV with explicit time, voltage channel, and physical base."""
    path = Path(path)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if (
            not reader.fieldnames
            or time_column not in reader.fieldnames
            or voltage_column not in reader.fieldnames
        ):
            raise ValueError("CSV must contain the requested time and voltage columns")
        if (
            reference_frequency_column is not None
            and reference_frequency_column not in reader.fieldnames
        ):
            raise ValueError("Requested frequency reference column is missing")
        rows = list(reader)
    if len(rows) < 2:
        raise ValueError("CSV must contain at least two samples")

    def values(column: str) -> NDArray[np.float64]:
        result = []
        for row in rows:
            token = (row.get(column) or "").strip()
            try:
                result.append(float(token) if token else float("nan"))
            except ValueError as exc:
                raise ValueError(f"Invalid numeric value in {column}") from exc
        return np.asarray(result, dtype=np.float64)

    times = values(time_column)
    if not np.isfinite(times).all():
        raise ValueError("Capture clock contains missing or nonfinite timestamps")
    reference = (
        None
        if reference_frequency_column is None
        else values(reference_frequency_column)
    )
    if reference is not None and not reference_source:
        raise ValueError("A frequency reference requires explicit provenance")
    return _make_playback(
        capture_id=hashlib.sha256(path.read_bytes()).hexdigest(),
        source_format="csv",
        channel=voltage_column,
        base_voltage_v=base_voltage_v,
        source_time_s=times,
        voltage_v=values(voltage_column),
        reference_hz=reference,
        reference_source=reference_source,
        segment_s=segment_s,
    )


def load_comtrade_ascii(
    cfg_path: Path,
    dat_path: Path,
    *,
    channel_idx: int,
    base_voltage_v: float,
    segment_s: tuple[float, float] | None = None,
) -> CapturePlayback:
    """Load ASCII COMTRADE CFG/DAT with explicit channel and voltage base."""
    cfg_path, dat_path = Path(cfg_path), Path(dat_path)
    lines = [
        line.strip() for line in cfg_path.read_text(encoding="utf-8-sig").splitlines()
    ]
    if len(lines) < 7:
        raise ValueError("Incomplete COMTRADE configuration")
    counts = [part.strip() for part in lines[1].split(",")]
    try:
        analog_count = int(
            counts[1][:-1] if counts[1].upper().endswith("A") else counts[1],
        )
        digital_count = int(
            counts[2][:-1] if counts[2].upper().endswith("D") else counts[2],
        )
    except (IndexError, ValueError) as exc:
        raise ValueError("Invalid COMTRADE channel counts") from exc
    if not 0 <= channel_idx < analog_count:
        raise ValueError("COMTRADE channel index is outside analog channels")
    channel_start = 2
    channel_lines = lines[channel_start : channel_start + analog_count]
    if len(channel_lines) != analog_count:
        raise ValueError("Incomplete COMTRADE analog channel list")
    channel = [part.strip() for part in channel_lines[channel_idx].split(",")]
    try:
        scale_a, offset_b = float(channel[5]), float(channel[6])
        unit = channel[4].lower()
    except (IndexError, ValueError) as exc:
        raise ValueError("Invalid COMTRADE channel scaling") from exc
    unit_scale = {"v": 1.0, "kv": 1000.0, "mv": 0.001}.get(unit)
    if unit_scale is None:
        raise ValueError("Selected COMTRADE analog channel must use voltage units")
    metadata_index = channel_start + analog_count + digital_count
    try:
        rate_count = int(lines[metadata_index + 1].split(",")[0])
        if rate_count < 1:
            raise ValueError
        fs_hz = float(lines[metadata_index + 2].split(",")[0])
    except (IndexError, ValueError) as exc:
        raise ValueError("Unsupported COMTRADE sampling-rate table") from exc
    if not np.isfinite(fs_hz) or fs_hz <= 0:
        raise ValueError("Invalid COMTRADE sampling rate")
    rows = [
        [
            float(value.strip()) if value.strip() else float("nan")
            for value in line.split(",")
        ]
        for line in dat_path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if len(rows) < 2 or any(len(row) < 2 + analog_count for row in rows):
        raise ValueError("Incomplete COMTRADE ASCII data")
    matrix = np.asarray(rows, dtype=np.float64)
    time_s = matrix[:, 1] * 1e-6
    if not np.isfinite(time_s).all():
        raise ValueError("COMTRADE timestamps must be finite")
    if not np.allclose(np.diff(time_s), 1.0 / fs_hz, rtol=1e-5, atol=1e-12):
        raise ValueError("COMTRADE timestamps disagree with configured sampling rate")
    raw = matrix[:, 2 + channel_idx]
    voltage_v = (scale_a * raw + offset_b) * unit_scale
    capture_id = hashlib.sha256(
        cfg_path.read_bytes() + dat_path.read_bytes(),
    ).hexdigest()
    return _make_playback(
        capture_id=capture_id,
        source_format="comtrade-ascii",
        channel=channel[1],
        base_voltage_v=base_voltage_v,
        source_time_s=time_s,
        voltage_v=voltage_v,
        segment_s=segment_s,
    )


def accuracy_report(
    playback: CapturePlayback,
    estimated_frequency_hz: object,
    *,
    estimated_phasor: object | None = None,
    reference_phasor: object | None = None,
) -> AccuracyReport:
    """Score only traceable references; absent reference metrics remain ``None``."""
    estimated = np.asarray(estimated_frequency_hz, dtype=np.float64)
    if estimated.shape != playback.time_s.shape:
        raise ValueError("Estimated frequency must match playback samples")
    frequency_rmse = None
    frequency_count = 0
    if playback.reference_hz is not None and playback.reference_valid is not None:
        mask = playback.valid & playback.reference_valid & np.isfinite(estimated)
        frequency_count = int(np.count_nonzero(mask))
        if frequency_count:
            error = estimated[mask] - playback.reference_hz[mask]
            frequency_rmse = float(np.sqrt(np.mean(error**2)))
    tve = None
    phasor_count = 0
    if estimated_phasor is not None and reference_phasor is not None:
        estimate = np.asarray(estimated_phasor, dtype=np.complex128)
        reference = np.asarray(reference_phasor, dtype=np.complex128)
        if (
            estimate.shape != playback.time_s.shape
            or reference.shape != playback.time_s.shape
        ):
            raise ValueError("Phasors must match playback samples")
        mask = (
            playback.valid
            & np.isfinite(estimate)
            & np.isfinite(reference)
            & (np.abs(reference) > 0)
        )
        phasor_count = int(np.count_nonzero(mask))
        if phasor_count:
            tve = float(
                100.0
                * np.sqrt(
                    np.mean(
                        np.abs(estimate[mask] - reference[mask]) ** 2
                        / np.abs(reference[mask]) ** 2,
                    ),
                ),
            )
    return AccuracyReport(frequency_rmse, tve, frequency_count, phasor_count)


def compare_instruments(
    first: InstrumentOutput,
    second: InstrumentOutput,
) -> RelativeComparison:
    """Compare two identified instruments on one capture, without absolute truth."""
    if first.capture_id != second.capture_id:
        raise ValueError("Relative comparison requires the same capture identity")
    if first.instrument_id == second.instrument_id:
        raise ValueError("Relative comparison requires distinct instrument identities")
    if not np.array_equal(first.time_s, second.time_s):
        raise ValueError("Instrument outputs must use the same timestamps")
    if (
        first.frequency_hz.shape != first.time_s.shape
        or second.frequency_hz.shape != second.time_s.shape
    ):
        raise ValueError("Instrument frequency vectors must match timestamps")
    valid = (
        np.asarray(first.valid, dtype=bool)
        & np.asarray(second.valid, dtype=bool)
        & np.isfinite(first.frequency_hz)
        & np.isfinite(second.frequency_hz)
    )
    difference = np.full(first.time_s.shape, np.nan, dtype=np.float64)
    difference[valid] = first.frequency_hz[valid] - second.frequency_hz[valid]
    valid.setflags(write=False)
    difference.setflags(write=False)
    return RelativeComparison(
        first.capture_id,
        f"{first.instrument_id} minus {second.instrument_id} (relative, Hz)",
        difference,
        valid,
        int(np.count_nonzero(valid)),
    )
