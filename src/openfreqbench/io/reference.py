"""Strict two-column CSV readers for the independent reference protocol."""

from __future__ import annotations

from collections.abc import Callable
import csv
from pathlib import Path
from typing import TypeVar

from openfreqbench.application.reference import PhaseSample, ReferenceSample

_Sample = TypeVar("_Sample", PhaseSample, ReferenceSample)


def _read(
    path: Path,
    column: str,
    sample: Callable[[int, float], _Sample],
) -> list[_Sample]:
    rows: list[_Sample] = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            if next(reader, None) != ["time_ns", column]:
                raise ValueError(f"Expected exact header time_ns,{column}")
            for row in reader:
                if len(row) != 2 or not row[0].isascii() or not row[0].isdigit():
                    raise ValueError("Expected integer time_ns and one value")
                rows.append(sample(int(row[0]), float(row[1])))
        except (csv.Error, ValueError) as exc:
            raise ValueError(f"{column} line {reader.line_num}: {exc}") from exc
    return rows


def read_phase(path: Path) -> list[PhaseSample]:
    """Read only relative voltage phase and timestamps."""
    return _read(path, "angle_deg", PhaseSample)


def read_reference(path: Path) -> list[ReferenceSample]:
    """Read only independent frequency and timestamps."""
    return _read(path, "frequency_hz", ReferenceSample)
