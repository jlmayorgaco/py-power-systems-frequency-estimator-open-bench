"""Synthetic, offline regression checks for the CMI laboratory adapter."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
import sys

import pytest
from scripts import cmi_reference as cmi


def _pin(
    directory: Path,
    name: str,
    text: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = text.encode()
    (directory / cmi.MEMBERS / name).write_bytes(payload)
    monkeypatch.setitem(cmi.SHA256, name, hashlib.sha256(payload).hexdigest())


@pytest.fixture
def recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / cmi.MEMBERS).mkdir(parents=True)
    header = [f"unused_{i}" for i in range(65)]
    header[27:30] = ["PMU_TimeStamp", "PMU_VPhaseA_Real", "PMU_VPhaseA_Imaginary"]
    header[44] = "PMU_FREQUENCY"
    header[46] = "True_TimeStamp"
    header[63] = "True_FREQUENCY"
    lines = [",".join(header)]
    for i in range(10):
        # A +125 mHz offset crosses the phase cut. Decoy PMU frequency is 60 Hz.
        theta = math.radians(178 + 0.9 * i)
        row = ["NaN"] * 65
        row[27] = row[46] = f"12345.{200000 * i + i % 2:07d}"
        row[28] = str(math.cos(theta))
        row[29] = str(math.sin(theta))
        row[44] = "60"
        row[63] = "50"
        lines.append(",".join(row))
    # Identical clock labels on different days must never become common support.
    for run in (cmi.RUN, cmi.CONTROL):
        _pin(tmp_path, f"{run}.csv", "\n".join(lines), monkeypatch)
        _pin(tmp_path, f"{run}_Parameters.csv", "Fs,50\nF0,50\nFin,50\n", monkeypatch)
    return tmp_path


def test_phase_against_setpoint_only(recording: Path) -> None:
    result = cmi.reproduce(recording)
    assert result["frames_adjusted_by_minus_100_ns"] == 5
    assert result["first_midpoint_ns"] == 5_025_050_000_000
    assert result["last_midpoint_ns"] == 5_025_130_000_000
    assert result["max_audit_difference_mhz"] <= 1e-6
    summary = result["summary"]
    assert summary["kind"] == "setpoint"
    assert summary["uncertainty_mhz"] is None
    assert summary["pairs"] == summary["interpolated_pairs"] == 5
    assert summary["boundary_midpoints"] == 4
    for method in summary["methods"].values():
        for key in ("bias_mhz", "mae_mhz", "rms_mhz", "p95_abs_mhz"):
            assert method[key] == pytest.approx(125.0, rel=0, abs=1e-6)


def test_wrong_date_is_rejected(
    recording: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["cmi_reference", str(recording), "--wrong-date"])
    with pytest.raises(SystemExit) as stop:
        cmi.main()
    output = capsys.readouterr()
    assert stop.value.code == 2
    assert "No common midpoint" in output.err
    assert not output.out


@pytest.mark.parametrize("suffix", [".csv", "_Parameters.csv"])
def test_changed_input_rejected_before_parsing(recording: Path, suffix: str) -> None:
    path = recording / cmi.MEMBERS / f"{cmi.RUN}{suffix}"
    path.write_bytes(b"X" + path.read_bytes()[1:])
    with pytest.raises(ValueError, match="SHA-256"):
        cmi.reproduce(recording)


@pytest.mark.parametrize(
    ("suffix", "old", "new", "count", "message"),
    [
        (".csv", "True_FREQUENCY", "True_FREQUENCY_mHz", 1, "units"),
        ("_Parameters.csv", "Fin,50", "Fin,50000", 1, "Fin"),
        ("_Parameters.csv", "Fs,50", "Fs,25", 1, "Fs"),
        (".csv", "12345.0000000", "12345.0000001", 1, "matching"),
        (".csv", "12345.0000000", "12345.0000002", 2, "residual"),
        (".csv", ",50,NaN", ",50000,NaN", 1, "True_FREQUENCY"),
    ],
)
def test_invalid_source_contract(
    recording: Path,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
    old: str,
    new: str,
    count: int,
    message: str,
) -> None:
    name = f"{cmi.RUN}{suffix}"
    text = (recording / cmi.MEMBERS / name).read_text()
    _pin(recording, name, text.replace(old, new, count), monkeypatch)
    with pytest.raises(ValueError, match=message):
        cmi.reproduce(recording)


def test_audit_rejects_incorrect_aggregate_or_support(recording: Path) -> None:
    frames = cmi.read_run(recording, cmi.RUN)
    summary = cmi.reproduce(recording)["summary"]
    summary["methods"]["slope5"]["mae_mhz"] += 1e-5
    with pytest.raises(ValueError, match=r"slope5\.mae_mhz"):
        cmi.audit(frames, summary)
    summary["pairs"] -= 1
    with pytest.raises(ValueError, match="support"):
        cmi.audit(frames, summary)
