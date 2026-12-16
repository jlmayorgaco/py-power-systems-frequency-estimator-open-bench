"""Streaming reader for the two-group field PMU CSV format."""

from __future__ import annotations

from collections.abc import Iterator
import csv
from dataclasses import dataclass
from datetime import datetime
import math
from pathlib import Path
import re

_CHANNELS = ("VA", "VB", "VC", "IA", "IB", "IC")
_GROUP = tuple(
    f"{channel}:{quantity}"
    for channel in _CHANNELS
    for quantity in ("Magnitude", "Angle")
)
HEADER = ("Timestamp", *_GROUP, *_GROUP, "Frequency", "Dfrequency")
_TIMESTAMP = re.compile(
    r"[0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}",
)


@dataclass(frozen=True, slots=True)
class Frame:
    """First-group phase A voltage phasor and frequency at a local timestamp."""

    timestamp: datetime
    magnitude: float
    angle_deg: float
    frequency_hz: float


def _frame(row: list[str], line: int) -> Frame:
    if len(row) != len(HEADER):
        raise ValueError(f"Line {line}: expected {len(HEADER)} columns, got {len(row)}")
    if not _TIMESTAMP.fullmatch(row[0]):
        raise ValueError(f"Line {line}: expected dd/mm/YYYY HH:MM:SS.fff timestamp")
    try:
        timestamp = datetime.strptime(row[0], "%d/%m/%Y %H:%M:%S.%f")
        values = [float(value) for value in row[1:]]
    except ValueError as exc:
        raise ValueError(f"Line {line}: invalid timestamp or numeric value") from exc
    if not all(math.isfinite(value) for value in values):
        raise ValueError(f"Line {line}: non-finite numeric value")
    magnitude, angle, frequency = values[0], values[1], values[-2]
    if magnitude <= 0 or not -180 <= angle <= 180 or frequency <= 0:
        raise ValueError(f"Line {line}: invalid phase A magnitude, angle, or frequency")
    return Frame(timestamp, magnitude, angle, frequency)


def iter_pmu(path: Path) -> Iterator[Frame]:
    """Yield frames in file order, rejecting ambiguous headers and nonincreasing times.

    Timestamps are naive local times as supplied by the file. Gaps are preserved.
    The first of the two identically named channel groups supplies the phasor.
    """
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next(reader, None)
            if header is None or tuple(header) != HEADER:
                raise ValueError("Expected the exact 27-column field PMU header")
            previous: datetime | None = None
            for row in reader:
                frame = _frame(row, reader.line_num)
                if previous is not None and frame.timestamp <= previous:
                    raise ValueError(
                        f"Line {reader.line_num}: timestamps must strictly increase",
                    )
                previous = frame.timestamp
                yield frame
            if previous is None:
                raise ValueError("Field PMU file contains no data rows")
        except csv.Error as exc:
            raise ValueError(f"Line {reader.line_num}: invalid CSV") from exc
