"""Independently audit the registered field PMU frequency comparison."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta
import hashlib
from itertools import pairwise
import json
import math
from pathlib import Path
import re
from typing import Any

import numpy as np

PINNED_SHA256 = "66ee6e3003d4bc5376048bf7866975327e477d3fc7e5f1616810613928629777"
TOLERANCE_MHZ = 1e-6
CHANNELS = ("VA", "VB", "VC", "IA", "IB", "IC")
GROUP = tuple(
    f"{channel}:{field}" for channel in CHANNELS for field in ("Magnitude", "Angle")
)
HEADER = ("Timestamp", *GROUP, *GROUP, "Frequency", "Dfrequency")
TIME_FORMAT = re.compile(
    r"[0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}",
)
STEP = timedelta(milliseconds=20)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_record(path: Path) -> tuple[list[datetime], np.ndarray, np.ndarray]:
    """Read all rows without dropping observations or inferring a time zone."""
    timestamps: list[datetime] = []
    angles: list[float] = []
    frequencies: list[float] = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if tuple(next(reader, ())) != HEADER:
            raise ValueError("Unexpected 27-column header")
        for row in reader:
            line = reader.line_num
            if len(row) != 27 or not TIME_FORMAT.fullmatch(row[0]):
                raise ValueError(f"Line {line}: invalid width or timestamp format")
            try:
                timestamp = datetime.strptime(row[0], "%d/%m/%Y %H:%M:%S.%f")
                numeric = [float(value) for value in row[1:]]
            except ValueError as exc:
                raise ValueError(f"Line {line}: invalid date or number") from exc
            if not all(math.isfinite(value) for value in numeric):
                raise ValueError(f"Line {line}: non-finite number")
            if numeric[0] <= 0 or not -180 <= numeric[1] <= 180 or numeric[-2] <= 0:
                raise ValueError(
                    f"Line {line}: invalid voltage magnitude, angle, or frequency",
                )
            if timestamps and timestamp <= timestamps[-1]:
                raise ValueError(f"Line {line}: timestamps must strictly increase")
            timestamps.append(timestamp)
            angles.append(numeric[1])
            frequencies.append(numeric[-2])
    if len(timestamps) < 6:
        raise ValueError("At least six rows are required")
    return timestamps, np.asarray(angles), np.asarray(frequencies)


def statistics_mhz(differences: np.ndarray) -> dict[str, float]:
    """Compute moments and a linearly interpolated quantile independently."""
    values = [float(value) for value in differences]
    if not values or not all(math.isfinite(value) for value in values):
        raise ValueError("Expected finite paired differences")
    absolute = sorted(abs(value) for value in values)
    position = 0.95 * (len(absolute) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    percentile = absolute[lower] + (position - lower) * (
        absolute[upper] - absolute[lower]
    )
    return {
        "bias_mhz": math.fsum(values) / len(values),
        "mae_mhz": math.fsum(absolute) / len(values),
        "rms_mhz": math.sqrt(
            math.fsum(value * value for value in values) / len(values),
        ),
        "p95_abs_mhz": percentile,
    }


def audit(path: Path, expected_sha256: str | None = PINNED_SHA256) -> dict[str, Any]:
    """Compute both estimates on all fully supported windows of a pinned record."""
    digest = file_sha256(path)
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError(f"SHA-256 mismatch, expected {expected_sha256}, got {digest}")
    times, angles, reported = read_record(path)
    contiguous: list[bool] = []
    gaps = []
    for previous, current in pairwise(times):
        delta = current - previous
        intervals, remainder = divmod(delta, STEP)
        if remainder or intervals < 1:
            raise ValueError(
                f"Cadence is not an integer multiple of 20 ms at {current}",
            )
        contiguous.append(intervals == 1)
        if intervals > 1:
            gaps.append(
                {
                    "after": previous.isoformat(timespec="milliseconds"),
                    "before": current.isoformat(timespec="milliseconds"),
                    "missing_frames": intervals - 1,
                },
            )
    wrapped = (np.diff(angles) + 180.0) % 360.0 - 180.0
    ambiguous = np.flatnonzero(np.asarray(contiguous) & (wrapped == -180.0))
    if ambiguous.size:
        raise ValueError(
            f"Ambiguous half turn between rows {ambiguous[0]} and {ambiguous[0] + 1}",
        )
    supported = np.lib.stride_tricks.sliding_window_view(np.asarray(contiguous), 5).all(
        axis=1,
    )
    if not supported.any():
        raise ValueError("No consecutive six-frame windows")
    windows = np.lib.stride_tricks.sliding_window_view(angles, 6)[supported]
    # Each window is unwrapped locally. The five-frame fits use centered times.
    unwrapped = np.unwrap(np.deg2rad(windows), axis=1)
    time_axis = (np.arange(5, dtype=float) - 2) * 0.02
    design = np.column_stack((np.ones(5), time_axis))
    left = np.linalg.lstsq(design, unwrapped[:, :5].T, rcond=None)[0][1]
    right = np.linalg.lstsq(design, unwrapped[:, 1:].T, rcond=None)[0][1]
    increment = (windows[:, 3] - windows[:, 2] + 180.0) % 360.0 - 180.0
    estimates = {
        "increment": 50.0 + increment / 360.0 / 0.02,
        "slope5": 50.0 + (left + right) / (2 * 2 * np.pi),
    }
    comparator = np.lib.stride_tricks.sliding_window_view(reported, 6)[
        supported,
        2:4,
    ].mean(axis=1)
    methods = {
        name: statistics_mhz((estimate - comparator) * 1000.0)
        for name, estimate in estimates.items()
    }
    boundary = [times[0] + timedelta(milliseconds=n) for n in (10, 30)]
    boundary += [times[-1] - timedelta(milliseconds=n) for n in (30, 10)]
    return {
        "sha256": digest,
        "rows": len(times),
        "nominal_hz": 50.0,
        "cadence_ms": 20,
        "angle_unit": "degrees",
        "boundary_midpoints_without_support": [
            x.isoformat(timespec="milliseconds") for x in boundary
        ],
        "missing_intervals": gaps,
        "excluded_windows": int((~supported).sum()),
        "pairs": int(supported.sum()),
        "methods": methods,
    }


def check_summary(actual: dict[str, Any], supplied: dict[str, Any]) -> None:
    """Require exact identity and count, then compare all statistics in mHz."""
    expected = supplied.get("summary", supplied)
    for key in ("sha256", "pairs"):
        if actual[key] != expected.get(key):
            raise ValueError(
                f"{key} mismatch: {actual[key]} versus {expected.get(key)}",
            )
    for method in ("increment", "slope5"):
        for key in ("bias_mhz", "mae_mhz", "rms_mhz", "p95_abs_mhz"):
            value = expected.get("methods", {}).get(method, {}).get(key)
            if (
                isinstance(value, bool)
                or not isinstance(value, int | float)
                or not math.isfinite(value)
                or abs(actual["methods"][method][key] - value) > TOLERANCE_MHZ
            ):
                raise ValueError(
                    f"{method}.{key} mismatch: {actual['methods'][method][key]} versus {value}",
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    try:
        result = audit(args.csv)
        if args.check:
            check_summary(result, json.loads(args.check.read_text(encoding="utf-8")))
    except (OSError, ValueError, csv.Error, TypeError, KeyError) as exc:
        parser.exit(1, f"Audit failed: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
