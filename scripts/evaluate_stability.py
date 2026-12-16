"""Low-SNR stationary diagnostic on paired synthetic inputs with finite-interval slopes."""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns, process_time_ns

import numpy as np

from openfreqbench.cli.commands.pilot import DEFAULT_PILOT, load_pilot
from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.core.registry import EstimatorRegistry
from openfreqbench.estimators.frame_spectral import FFTPeakEstimator, GoertzelEstimator
from openfreqbench.estimators.frame_tracking import PhaseFrameTracker
from openfreqbench.estimators.frame_tracking_ipdft import IpDftFrameEstimator
from openfreqbench.estimators.frame_tracking_kf import KalmanPhasorTracker
from openfreqbench.estimators.frame_tracking_tf import TaylorFourierFrameEstimator
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.io.trace_store import new_directory

FS = 10000
SIZE = 2000
BLOCKS = 10
WARMUP = 3
CADENCE = FS / SIZE


def methods():
    for name, description in load_pilot(DEFAULT_PILOT)["methods"].items():
        method = EstimatorRegistry.build(
            name,
            config={**description.get("config", {}), "fs": float(FS)},
        )
        method.reset()
        yield name, method
    for control in (FFTPeakEstimator(), GoertzelEstimator()):
        control.configure(fs_hz=FS, window_size=SIZE)
        yield type(control).__name__, control
    yield (
        "SRF_PLL.phase",
        PhaseFrameTracker(
            SRFPLLEstimator(config={"fs": FS}),
            fs_hz=FS,
            window_s=SIZE / FS,
            report_rate_hz=CADENCE,
            voltage_base_v_rms=1.0,
        ),
    )
    yield "IpDFT.frame", IpDftFrameEstimator(fs_hz=FS, window_samples=SIZE)
    yield (
        "TaylorFourier.frame",
        TaylorFourierFrameEstimator(
            fs_hz=FS,
            window_s=SIZE / FS,
            report_rate_hz=CADENCE,
        ),
    )
    yield "KalmanPhasor.frame", KalmanPhasorTracker(fs_hz=FS, report_rate_hz=FS)


def assess(values, max_missing):
    if not 0 <= max_missing <= 1:
        raise ValueError("max_missing must be in [0,1]")
    values = np.asarray(values, dtype=float)
    if values.ndim != 1 or values.size < 2:
        raise ValueError("At least two successive observations are required")
    valid = np.isfinite(values)
    adjacent = valid[1:] & valid[:-1]
    fe = values[valid] - 60.0
    differences = (values[1:][adjacent] - values[:-1][adjacent]) * CADENCE
    missing = int((~valid).sum())
    boundary = int(np.count_nonzero(valid & ((values <= 40.0) | (values >= 80.0))))
    return {
        "reports": len(values),
        "missing": missing,
        "at_or_outside_40_80_hz": boundary,
        "valid_intervals": len(differences),
        "fe_rmse_hz": float(np.sqrt(np.mean(fe**2))) if fe.size else None,
        "interval_rfe_rmse_hz_s": (
            float(np.sqrt(np.mean(differences**2))) if differences.size else None
        ),
        "passes_finiteness": bool(
            differences.size and missing <= max_missing * len(values),
        ),
    }


def evaluate(snr, seed, max_missing):
    t = np.arange(SIZE * BLOCKS) / FS
    noise = np.random.default_rng(seed).normal(size=t.size)
    voltage = np.sin(2 * np.pi * 60 * t + 0.25) + noise * np.sqrt(
        0.5 / 10 ** (snr / 10),
    )
    fingerprint = sha256(voltage.astype("<f8").tobytes()).hexdigest()
    for name, method in methods():
        freq = []
        start_cpu = process_time_ns()
        start_wall = perf_counter_ns()
        for block in range(BLOCKS):
            start = block * SIZE
            stop = start + SIZE
            if isinstance(method, FFTPeakEstimator | GoertzelEstimator):
                frame = PMU_Input(
                    float((t[start] + t[stop - 1]) / 2),
                    tuple(voltage[start:stop]),
                )
                value = method.update(frame).samples[0]
            else:
                result = None
                for i in range(start, stop):
                    result = method.update(float(voltage[i]), float(t[i]))
                value = (
                    result.frequency_hz if result is not None and result.valid else None
                )
            freq.append(float(value) if value is not None else np.nan)
        wall = perf_counter_ns() - start_wall
        cpu = process_time_ns() - start_cpu
        yield {
            "snr_db": snr,
            "seed": seed,
            "signal_sha256": fingerprint,
            "method": name,
            "wall_ms_per_record": wall / 1e6,
            "cpu_ms_per_record": cpu / 1e6 if cpu > 0 else None,
            **assess(freq[WARMUP:], max_missing),
            "frequency_hz": [x if np.isfinite(x) else None for x in freq[WARMUP:]],
        }


def run(output: Path, max_missing=0.0):
    rows = [
        row
        for i, snr in enumerate((10, 20, 30))
        for row in evaluate(snr, 88100 + i, max_missing)
    ]
    passed = all(row["passes_finiteness"] for row in rows)
    names = [row["method"] for row in rows if row["snr_db"] == 10]
    if len(set(names)) != 12:
        raise ValueError("Expected twelve distinct methods")
    for db in (10, 20, 30):
        group = [row for row in rows if row["snr_db"] == db]
        if [row["method"] for row in group] != names or len(
            {row["signal_sha256"] for row in group},
        ) != 1:
            raise ValueError("Inconsistent method order or unpaired signals")
    with new_directory(output) as stage:
        with (stage / "scores.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=[k for k in rows[0] if k != "frequency_hz"],
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(rows)
        meta = {
            "max_missing": max_missing,
            "passed": passed,
            "fs_hz": FS,
            "cadence_hz": CADENCE,
            "warmup_s": WARMUP / CADENCE,
            "duration_s": BLOCKS / CADENCE,
            "rows": rows,
        }
        (stage / "report.json").write_text(
            json.dumps(meta, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        lines = [
            "# Stationary noise diagnostic",
            "",
            "Each method saw the same two-second waveform within each SNR group. The nominal tone is 60 Hz. The first 0.6 s is warm-up. Seven estimates are read at 5 reports/s. Adjacent frequency differences give a 200 ms slope error. Missing reports never bridge intervals. Times include updating the full record in Python. Finiteness does not imply accuracy. The 40 and 80 Hz boundaries flag possible clipping for review. The phasor Kalman filter outputs at sample rate before decimation. Methods have different temporal support. These measurements do not establish real-time delivery or instantaneous RoCoF.",
            "",
            "| SNR (dB) | Method | Missing | At or outside 40-80 Hz | FE RMSE (Hz) | Slope RMSE (Hz/s) | Wall (ms) | CPU (ms) |",
            "|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
        for row in rows:
            fields = [
                row[k]
                for k in (
                    "snr_db",
                    "method",
                    "missing",
                    "at_or_outside_40_80_hz",
                    "fe_rmse_hz",
                    "interval_rfe_rmse_hz_s",
                    "wall_ms_per_record",
                    "cpu_ms_per_record",
                )
            ]
            lines.append(
                "| "
                + " | ".join(
                    (
                        f"{v:.6g}"
                        if isinstance(v, float)
                        else str(v) if v is not None else "unresolved"
                    )
                    for v in fields
                )
                + " |",
            )
        (stage / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-missing", type=float, default=0.0)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.output, args.max_missing) else 1)
