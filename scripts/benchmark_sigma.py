"""Compare per-sample kernels on identical inputs in two clean checkouts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import time

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.identity import array_id
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.scenarios.matrix import build_case


def run(out: Path, baseline: Path | None) -> None:
    out.mkdir(exist_ok=False, parents=True)
    results = []
    with threadpool_limits(limits=1):
        for scenario in ("G1_E1_1_Pure_60Hz", "G1_E2_Gaussian_Noise", "G2_E2_FreqRamp"):
            case = build_case(scenario, 123, None)
            for method in ("CKF", "UKF"):
                times = case.t.tolist()
                voltage = case.v[:, 0].tolist()
                est = EstimatorRegistry.build(
                    method,
                    config={"fs": float(case.state.fs_hz)},
                )
                timings = []
                for _ in range(6 if scenario.startswith("G1_E1") else 1):
                    est.reset()
                    start = time.perf_counter()
                    trace = [
                        est.update(v, t) for v, t in zip(voltage, times, strict=True)
                    ]
                    timings.append(time.perf_counter() - start)
                y = np.array([item.frequency_hz for item in trace])
                valid = np.array([item.valid for item in trace])
                if not valid.any() or not np.isfinite(y[valid]).all():
                    raise ValueError("Invalid output")
                name = f"{method}-{scenario}.npz"
                signal = array_id(case.v[:, 0])
                np.savez(out / name, y=y, valid=valid, signal=signal)
                row = dict(
                    method=method,
                    scenario=scenario,
                    seed=123,
                    signal=signal,
                    samples=len(y),
                    valid=int(valid.sum()),
                    fs_hz=float(case.state.fs_hz),
                    rmse_hz=float(np.mean((y[valid] - case.f_true[valid]) ** 2) ** 0.5),
                    median_s=(
                        float(np.median(timings[1:])) if len(timings) > 1 else None
                    ),
                    times_s=timings[1:],
                )
                if baseline and method == "CKF":
                    with np.load(baseline / name) as old:
                        if signal != old["signal"].item():
                            raise ValueError("Mismatched input")
                        np.testing.assert_array_equal(valid, old["valid"])
                        np.testing.assert_allclose(y, old["y"], atol=1e-8, rtol=0)
                        row["drift_hz"] = float(np.nanmax(np.abs(y - old["y"])))
                print(row, flush=True)
                results.append(row)
    info = dict(
        python=platform.python_version(),
        cpu=platform.processor(),
        numpy=np.__version__,
        threads=1,
        runs=results,
    )
    (out / "results.json").write_text(
        json.dumps(info, indent=2, allow_nan=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    run(args.output, args.baseline)
