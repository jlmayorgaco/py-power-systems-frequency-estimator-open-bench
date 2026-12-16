"""Reproduce a pinned PMU comparison with the CMI calibrator setpoint offline."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import io
import json
import math
from pathlib import Path
import re
from typing import Any

import numpy as np
from scripts.audit_pmu_record import TOLERANCE_MHZ, statistics_mhz

from openfreqbench.application.reference import (
    PhaseSample,
    RecordKind,
    ReferenceProtocol,
    ReferenceSample,
    score_reference,
)

DOI = "10.5281/zenodo.6670032"
MEMBERS = Path("ENA460_ELCOM_ENA460-PMU_EVIP110487-1_F050_Fs50_M/RawData/SteadyState")
RUN = "20211012152515_PMU_Interactive_SteadyState"
CONTROL = "20211014112324_PMU_Interactive_SteadyState"
SHA256 = {
    f"{RUN}.csv": "6956869bc16a31aa439c66031655ce8765c62f8710d4eaeb40247da7b3192395",
    f"{RUN}_Parameters.csv": "d2c26c5e2942bc4eff2ba5c6079db2b52f24184d8f5654cabed8342740d4b291",
    f"{CONTROL}.csv": "f178ed7bdfbc5cc9892f30f3aae41953a1367760d1b04f7bcfe6b108dd8382b5",
    f"{CONTROL}_Parameters.csv": "5123b90446bc134a31a8a347c8d13cfaaad92a1a27f1f2c647bce4a7d4fce7d9",
}
COLUMNS = {
    27: "PMU_TimeStamp",
    28: "PMU_VPhaseA_Real",
    29: "PMU_VPhaseA_Imaginary",
    46: "True_TimeStamp",
    63: "True_FREQUENCY",
}
STEP_NS = 20_000_000
ORIGIN = datetime(2021, 10, 12)


@dataclass(frozen=True)
class Frame:
    time_ns: int
    residual_ns: int
    voltage: complex
    setpoint_hz: float


def _csv(directory: Path, filename: str) -> list[list[str]]:
    data = (directory / MEMBERS / filename).read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256[filename]:
        raise ValueError(f"SHA-256 mismatch for {filename}")
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True))


def _time(day: str, stamp: str) -> tuple[int, int]:
    """Decode HMMSS.fffffff or HHMMSS.fffffff on the source's 50 fps grid."""
    if not re.fullmatch(r"[0-9]{5,6}\.[0-9]{7}", stamp):
        raise ValueError("Invalid CMI timestamp")
    clock, digits = stamp.split(".")
    second = datetime.strptime(day + clock.zfill(6), "%Y%m%d%H%M%S")
    seconds = (second - ORIGIN) // timedelta(seconds=1)
    ticks, residual = divmod(int(digits) * 100, STEP_NS)
    if residual not in (0, 100):
        raise ValueError("Unexpected timestamp residual on the 20 ms grid")
    return seconds * 1_000_000_000 + ticks * STEP_NS, residual


def read_run(directory: Path, run: str) -> list[Frame]:
    """Read a pinned run. Its two time tags must agree before grid conversion."""
    parameters = _csv(directory, f"{run}_Parameters.csv")
    for key in ("Fs", "F0", "Fin"):
        if [float(value) for name, value in parameters if name == key] != [50.0]:
            raise ValueError(f"Expected {key} = 50 Hz")

    header, *rows = _csv(directory, f"{run}.csv")
    if len(header) != 65 or any(header[i] != name for i, name in COLUMNS.items()):
        raise ValueError("Unexpected CMI channel names or units")
    frames = []
    for row in rows:
        if len(row) != 65 or row[27] != row[46]:
            raise ValueError("Expected matching PMU and source timestamps")
        time_ns, residual = _time(run[:8], row[27])
        voltage = complex(float(row[28]), float(row[29]))
        if not voltage or not math.isfinite(abs(voltage)):
            raise ValueError("Invalid phase A voltage phasor")
        setpoint = float(row[63])
        if setpoint != 50.0:
            raise ValueError("True_FREQUENCY must match Fin in Hz")
        frames.append(Frame(time_ns, residual, voltage, setpoint))
    return frames


def audit(frames: list[Frame], summary: dict[str, Any]) -> float:
    """Check the full contiguous support and recompute differences from complex data."""
    times = np.array([frame.time_ns for frame in frames])
    pairs = len(frames) - 5
    if not np.all(np.diff(times) == STEP_NS) or summary["pairs"] != pairs:
        raise ValueError("Inconsistent midpoint support")
    voltage = np.array([frame.voltage for frame in frames])
    # F0 = Fin. Work directly in relative radians and seconds. The middle
    # increment is the argument of a phasor product, independent of atan2 in degrees.
    increments = np.angle(voltage[3:-2] * voltage[2:-3].conj()) / 0.02
    radians = np.unwrap(np.angle(voltage))
    windows = np.lib.stride_tricks.sliding_window_view(radians, 5)
    design = np.column_stack((np.ones(5), np.arange(5) * 0.02))
    slopes = np.linalg.lstsq(design, windows.T, rcond=None)[0][1]
    differences = {
        "increment": increments,
        "slope5": (slopes[1:] + slopes[:-1]) / 2,
    }
    maximum = 0.0
    for name, values in differences.items():
        expected = statistics_mhz(values * (1000 / math.tau))
        for key, value in expected.items():
            error = abs(summary["methods"][name][key] - value)
            if not math.isfinite(error) or error > TOLERANCE_MHZ:
                raise ValueError(f"Audit mismatch in {name}.{key}")
            maximum = max(maximum, error)
    return maximum


def reproduce(directory: Path, *, wrong_date: bool = False) -> dict[str, Any]:
    """Score one complete run or reject the same-length cross-date control."""
    frames = read_run(directory, RUN)
    source = read_run(directory, CONTROL) if wrong_date else frames
    phase = [
        PhaseSample(
            frame.time_ns,
            math.degrees(math.atan2(frame.voltage.imag, frame.voltage.real)),
        )
        for frame in frames
    ]
    reference = [ReferenceSample(frame.time_ns, frame.setpoint_hz) for frame in source]
    protocol = ReferenceProtocol(
        nominal_hz=50,
        report_rate_hz=50,
        reference_rate_hz=50,
        kind=RecordKind.SETPOINT,
        phase_source="ELCOM-ENA460-PMU-VPhaseA",
        reference_source="CMI-PMUCal-True_FREQUENCY",
        time_base="CMI-20211012-midnight",
        uncertainty_mhz=None,
    )
    result = score_reference(phase, reference, protocol)
    if wrong_date:
        raise ValueError("Unexpected acceptance of different dates")
    return {
        "doi": DOI,
        "license": "CC-BY-4.0",
        "source_test_status": "Fail",
        "csv_sha256": {
            key: value for key, value in SHA256.items() if key.startswith(RUN)
        },
        "frames_adjusted_by_minus_100_ns": sum(
            frame.residual_ns == 100 for frame in frames
        ),
        "first_midpoint_ns": frames[0].time_ns + 50_000_000,
        "last_midpoint_ns": frames[-1].time_ns - 50_000_000,
        "audit_tolerance_mhz": TOLERANCE_MHZ,
        "max_audit_difference_mhz": audit(frames, result),
        "summary": result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Root of the extracted archive")
    parser.add_argument(
        "--wrong-date",
        action="store_true",
        help="Use 14 October setpoints with 12 October phase, expecting rejection",
    )
    args = parser.parse_args()
    try:
        result = reproduce(args.directory, wrong_date=args.wrong_date)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
