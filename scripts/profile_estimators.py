"""Profile frame controls on a fixed short step and ramp with paired additive noise."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import yaml

from openfreqbench.core.pmu_frames import PMU_Input
from openfreqbench.estimators.base import profile_frame
from openfreqbench.estimators.frame_spectral import FFTPeakEstimator, GoertzelEstimator
from openfreqbench.io.trace_store import new_directory
from openfreqbench.scenarios.generators import (
    generate_frequency_ramp,
    generate_frequency_step,
)

SUITE = Path(__file__).resolve().parents[1] / "examples" / "suites" / "smoke_m6.yaml"


def run(output: Path, suite: Path = SUITE) -> float:
    """Time the full simulation, estimation, scoring and atomic export after imports."""
    start = time.perf_counter()
    raw = suite.read_bytes()
    config = yaml.safe_load(raw)
    fs = config["fs_hz"]
    nominal = config["nominal_hz"]
    size = config["window_size"]
    dt = size / fs
    rng = np.random.default_rng(config["seed"])
    common = dict(f0_hz=nominal, fs_hz=fs, duration_s=config["duration_s"])
    signals = {
        "step": generate_frequency_step(
            **common,
            steps=[(config["step_s"], config["step_hz"])],
        ),
        "ramp": generate_frequency_ramp(**common, rocof_hz_s=config["rocof_hz_s"]),
    }
    rows = []
    for kind, (voltage, truth) in signals.items():
        midpoints = (np.arange(0, len(voltage) - size + 1, size) + (size - 1) / 2) / fs
        reference = np.interp(midpoints, truth["t"], truth["f_true_hz"])
        for snr in config["snr_db"]:
            noise = rng.normal(size=len(voltage)) * np.sqrt(
                np.mean(voltage**2) / 10 ** (snr / 10),
            )
            signal = voltage + noise
            frames = [
                PMU_Input(float(t), tuple(signal[i * size : (i + 1) * size]))
                for i, t in enumerate(midpoints)
            ]
            for cls in (FFTPeakEstimator, GoertzelEstimator):
                estimator = cls()
                estimator.configure(fs_hz=fs, window_size=size, nominal_hz=nominal)
                records = [profile_frame(estimator, frame) for frame in frames]
                frequency = np.array([entry.output.samples[0] for entry in records])
                fe = frequency - reference
                # Differences over identical time intervals, including one straddling
                # the step. This is a reporting-interval slope, not instantaneous RoCoF.
                rfe = np.diff(fe) / dt
                if (
                    not np.all(np.isfinite(fe))
                    or not np.all(np.isfinite(rfe))
                    or not rfe.size
                ):
                    raise ValueError(
                        "Expected finite estimates and at least two frames",
                    )
                rows.append(
                    {
                        "scenario": kind,
                        "snr_db": snr,
                        "method": cls.__name__,
                        "n": len(records),
                        "fe_abs_p95_hz": float(np.percentile(np.abs(fe), 95)),
                        "interval_rfe_abs_p95_hz_s": float(
                            np.percentile(np.abs(rfe), 95),
                        ),
                        "alg_latency_s": estimator.alg_latency_s,
                        "prediction_sha256": hashlib.sha256(
                            frequency.astype("<f8").tobytes(),
                        ).hexdigest(),
                        "avg_tte_ms": float(np.mean([rec.t_wall_ns for rec in records]))
                        / 1e6,
                        "avg_cpu_ms": float(np.mean([rec.t_cpu_ns for rec in records]))
                        / 1e6,
                    },
                )
    stable = [
        {k: v for k, v in row.items() if k not in {"avg_tte_ms", "avg_cpu_ms"}}
        for row in rows
    ]
    payload = json.dumps(stable, sort_keys=True, allow_nan=False).encode()
    with new_directory(output) as stage:
        with (stage / "profile.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        summary = {
            "seed": config["seed"],
            "suite_sha256": hashlib.sha256(raw).hexdigest(),
            "results_sha256": hashlib.sha256(payload).hexdigest(),
            "results": stable,
            "timing_scope": "CPU and wall times are observational. Only algorithmic latency is deterministic.",
        }
        (stage / "summary.json").write_text(
            json.dumps(summary, indent=2, allow_nan=False),
            encoding="utf-8",
        )
    return time.perf_counter() - start


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--suite", type=Path, default=SUITE)
    args = parser.parse_args()
    elapsed = run(args.output, args.suite)
    print(f"Frame smoke suite: {elapsed:.4f} s")
    if elapsed > 5:
        raise SystemExit("Smoke workload exceeded the 5 s budget")
