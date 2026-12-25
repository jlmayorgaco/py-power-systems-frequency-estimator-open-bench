"""Measure the bias of RDFT, FFTPeak and WLS against window length (#294).

Each row is one deterministic trace fed sample by sample. Statistics cover the
valid outputs delivered from 0.5 s to 2 s.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry

FS = 10_000.0
SAMPLES = 20_000
SETTLE = 5_000
WINDOWS = (64, 128, 200, 256, 400, 500, 512, 1000, 1024, 2000, 2048)
OPTIONS: dict[str, tuple[dict[str, Any], ...]] = {
    "RDFT": ({},),
    "FFTPeak": ({}, {"interpolation_policy": "hann-three-point-v1"}),
    "WLS": ({}, {"criterion_policy": "real-ls-v1"}),
}
STRESS = ("tone", "offset_1hz", "dc_0.1", "harmonic5_0.05", "noise_40db")


def signal(kind: str, frequency_hz: float) -> np.ndarray[Any, Any]:
    """Return a unit sine with one controlled departure from the clean tone."""
    phase = 2 * np.pi * frequency_hz * np.arange(1, SAMPLES + 1) / FS
    v = np.sin(phase)
    if kind == "dc_0.1":
        v = v + 0.1
    elif kind == "harmonic5_0.05":
        v = v + 0.05 * np.sin(5 * phase)
    elif kind == "noise_40db":
        sigma = np.sqrt(0.5 * 1e-4)
        v = v + np.random.default_rng(294).normal(0.0, sigma, SAMPLES)
    elif kind not in ("tone", "offset_1hz"):
        raise ValueError(f"Unknown signal: {kind}")
    return v


def measure(
    method: str,
    nominal_hz: float,
    config: dict[str, Any],
    kind: str = "tone",
) -> dict[str, Any]:
    """Score one trace. Statistics are None when no output is valid."""
    settings = {"fs": FS, **config}
    if method == "RDFT":
        settings["nominal_hz"] = nominal_hz
    estimator = EstimatorRegistry.build(method, config=settings)
    truth = nominal_hz + (1.0 if kind == "offset_1hz" else 0.0)
    outputs = [
        estimator.update(float(v), i / FS) for i, v in enumerate(signal(kind, truth))
    ]
    error = np.array([o.frequency_hz - truth for o in outputs[SETTLE:] if o.valid])
    row: dict[str, Any] = {
        "method": method,
        "signal": kind,
        "nominal_hz": nominal_hz,
        "options": ";".join(f"{k}={v}" for k, v in config.items()) or "default",
        "structural_latency_samples": estimator.structural_latency_samples(),
        "valid_fraction": len(error) / (SAMPLES - SETTLE),
        "bias_hz": None,
        "rmse_hz": None,
        "peak_to_peak_hz": None,
    }
    if len(error):
        row["bias_hz"] = float(np.mean(error))
        row["rmse_hz"] = float(np.sqrt(np.mean(error**2)))
        row["peak_to_peak_hz"] = float(np.ptp(error))
    return row


def study() -> list[dict[str, Any]]:
    """Return defaults, the length sweep, integer-cycle options and stress cases."""
    rows = []
    for nominal in (50.0, 60.0):
        for method, options in OPTIONS.items():
            rows.append(measure(method, nominal, {}))
            rows += [
                measure(method, nominal, {"window_size": n, **option})
                for option in options
                for n in WINDOWS
            ]
        cycles = [
            {"window_policy": "nominal-cycles-v1", "nominal_cycles": n} for n in (3, 6)
        ]
        rows += [measure("RDFT", nominal, option) for option in cycles]
        rows += [
            measure("RDFT", nominal, {"window_size": n, "phase_avg": n})
            for n in (500, 1000)
        ]
        for method, choices in {
            "RDFT": ({}, cycles[0]),
            "FFTPeak": OPTIONS["FFTPeak"],
            "WLS": OPTIONS["WLS"],
        }.items():
            rows += [
                measure(method, nominal, option, kind)
                for kind in STRESS[1:]
                for option in choices
            ]
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output: Path = parser.parse_args().output
    rows = study()
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: f"{v:.6f}" if isinstance(v, float) else v for k, v in row.items()},
            )


if __name__ == "__main__":
    main()
