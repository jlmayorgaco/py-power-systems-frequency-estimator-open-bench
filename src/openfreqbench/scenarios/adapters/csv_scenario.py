"""Pull-based CSV observations with optional reference channels kept separate."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import csv
from dataclasses import dataclass
import math
from pathlib import Path
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class CSVSample:
    """Observation at time in seconds, optional truth in Hz and Hz/s."""

    time: float
    signal: float
    f_true: float | None = None
    rocof_true: float | None = None


class CSVScenario:
    """Open the file afresh per iterator. Consume at most one record per request.

    Time must increase strictly. With an explicit sample rate, elapsed times must
    agree with the uniform sample grid within one part per million of one sample
    period (allowing for representational rounding of the input timestamps).
    """

    def __init__(
        self,
        path: str | Path,
        map: Mapping[str, str],
        fs_hz: float | None = None,
    ) -> None:
        self.path = Path(path)
        required = {"time", "signal"}
        allowed = required | {"f_true", "rocof_true"}
        if not isinstance(map, Mapping) or not required <= set(map) <= allowed:
            raise ValueError(
                f"{path}: map requires time and signal and allows f_true and rocof_true",
            )
        if any(
            not isinstance(name, str) or not name.strip() for name in map.values()
        ) or len(set(map.values())) != len(map):
            raise ValueError(f"{path}: map must contain unique, nonempty column names")
        if fs_hz is not None and (
            type(fs_hz) not in (int, float) or not math.isfinite(fs_hz) or fs_hz <= 0
        ):
            raise ValueError(f"{path}: fs_hz must be finite and positive")
        self.map = MappingProxyType(dict(map))
        self.fs_hz = fs_hz

    def __iter__(self) -> Iterator[CSVSample]:
        with self.path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            try:
                header = next(reader, [])
                if (
                    not header
                    or any(not key.strip() for key in header)
                    or len(set(header)) != len(header)
                ):
                    raise ValueError(
                        f"{self.path}:1: expected distinct, nonempty CSV headers",
                    )
                missing = set(self.map.values()).difference(header)
                if missing:
                    raise ValueError(
                        f"{self.path}:1: missing columns {sorted(missing)}",
                    )
                columns = {key: header.index(name) for key, name in self.map.items()}
                previous = None
                origin = 0.0
                for index, row in enumerate(reader):
                    where = f"{self.path}:{reader.line_num}"
                    if len(row) != len(header):
                        raise ValueError(
                            f"{where}: expected {len(header)} columns, got {len(row)}",
                        )
                    values = {}
                    for key, col in columns.items():
                        try:
                            number = float(row[col])
                        except ValueError as exc:
                            raise ValueError(
                                f"{where}: expected numeric {header[col]}",
                            ) from exc
                        if not math.isfinite(number):
                            raise ValueError(f"{where}: nonfinite {header[col]}")
                        values[key] = number
                    time = values["time"]
                    if previous is None:
                        origin = time
                    elif time <= previous:
                        raise ValueError(f"{where}: time must increase strictly")
                    if self.fs_hz is not None:
                        tolerance = max(
                            1e-6 / self.fs_hz,
                            math.ulp(time) + math.ulp(origin),
                        )
                        if abs(time - origin - index / self.fs_hz) > tolerance:
                            raise ValueError(
                                f"{where}: time inconsistent with fs_hz={self.fs_hz}",
                            )
                    previous = time
                    yield CSVSample(**values)
                if previous is None:
                    raise ValueError(f"{self.path}:2: no observation rows")
            except (csv.Error, UnicodeError) as exc:
                raise ValueError(
                    f"{self.path}:{max(reader.line_num,1)}: invalid CSV ({exc})",
                ) from exc
