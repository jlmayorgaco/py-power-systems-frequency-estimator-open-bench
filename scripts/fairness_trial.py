"""Run the isolated, paced resource-v1 fairness trial (issue 94)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import sys
import time
from typing import Any, cast

# Set these before importing NumPy/SciPy, including in spawned workers.
if __name__ in {"__main__", "__mp_main__"}:
    for _variable in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "BLIS_NUM_THREADS",
    ):
        os.environ[_variable] = "1"

import numpy as np

from openfreqbench.cli.commands.pilot import DEFAULT_PILOT, load_pilot
from openfreqbench.core.pmu_frames import PMU_Input, PMU_Output
from openfreqbench.core.registry import EstimatorRegistry
from openfreqbench.estimators.frame_spectral import FFTPeakEstimator, GoertzelEstimator
from openfreqbench.estimators.frame_tracking import (
    FrameTrackingEstimate,
    PhaseFrameTracker,
)
from openfreqbench.estimators.frame_tracking_ipdft import IpDftFrameEstimator
from openfreqbench.estimators.frame_tracking_kf import KalmanPhasorTracker
from openfreqbench.estimators.frame_tracking_tf import TaylorFourierFrameEstimator
from openfreqbench.estimators.monophasic.f0_pll.srf_pll import SRFPLLEstimator
from openfreqbench.io.trace_store import new_directory
from openfreqbench.metrics.fairness import evaluate_fairness
from openfreqbench.scenarios.suite import SuiteConfig, load_suite

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "examples/suites/resource_v1.yaml"
FRAMES = 24


def validate_suite(suite: SuiteConfig) -> tuple[float, int, float, int]:
    """Reject changes to the registered resource-v1 workload and limits."""
    if suite.name != "OFB-resource-v1" or len(suite.scenarios) != 1:
        raise ValueError("Expected the resource-v1 suite")
    scenario = suite.scenarios[0]
    if (
        scenario.id != "independent_200ms_frames"
        or scenario.fs_hz != 10_000
        or scenario.duration_s != 4.8
        or scenario.nominal_hz != 60
        or scenario.seed != 974001
        or scenario.parameters != {"snr_db": 20, "samples_per_frame": 2000}
        or suite.budgets.model_dump()
        != {
            "window_s": 0.2,
            "latency_ms_p95": 300.0,
            "rss_peak_mb": 256.0,
            "ignore_missing": (),
        }
    ):
        raise ValueError(
            "Resource-v1 workload or budgets differ from the registered protocol",
        )
    return scenario.fs_hz, 2000, scenario.nominal_hz, scenario.seed


def build_method(name: str, fs: float, size: int) -> Any:
    """Mirror evaluate_stability.methods without constructing unrelated methods."""
    descriptions = load_pilot(DEFAULT_PILOT)["methods"]
    if name in descriptions:
        return EstimatorRegistry.build(
            name,
            config={**descriptions[name].get("config", {}), "fs": fs},
        )
    if name in {"FFTPeakEstimator", "GoertzelEstimator"}:
        control = (
            FFTPeakEstimator() if name == "FFTPeakEstimator" else GoertzelEstimator()
        )
        control.configure(fs_hz=fs, window_size=size)
        return control
    if name == "SRF_PLL.phase":
        return PhaseFrameTracker(
            SRFPLLEstimator(config={"fs": fs}),
            fs_hz=fs,
            window_s=size / fs,
            report_rate_hz=fs / size,
            voltage_base_v_rms=1.0,
        )
    if name == "IpDFT.frame":
        return IpDftFrameEstimator(fs_hz=fs, window_samples=size)
    if name == "TaylorFourier.frame":
        return TaylorFourierFrameEstimator(
            fs_hz=fs,
            window_s=size / fs,
            report_rate_hz=fs / size,
        )
    if name == "KalmanPhasor.frame":
        return KalmanPhasorTracker(fs_hz=fs, report_rate_hz=fs)
    raise ValueError(f"Unknown method: {name}")


def method_names() -> list[str]:
    """Discover the exact control list from the registered stability experiment."""
    from scripts.evaluate_stability import methods

    names = [name for name, _ in methods()]
    if len(names) != 12 or len(set(names)) != 12:
        raise ValueError("Expected twelve distinct registered methods")
    return names


def make_signal(fs: float, size: int, nominal: float, seed: int) -> np.ndarray:
    """Generate the common contiguous signal, split into nonoverlapping frames."""
    times = np.arange(FRAMES * size, dtype=np.float64) / fs
    noise = np.random.default_rng(seed).normal(size=times.size)
    voltage = np.sin(2 * np.pi * nominal * times) + noise * np.sqrt(0.5 / 100)
    return cast(np.ndarray, voltage.reshape(FRAMES, size))


def signal_digest(signal: np.ndarray) -> str:
    return hashlib.sha256(signal.astype("<f8", copy=False).tobytes()).hexdigest()


def peak_rss_mb() -> float:
    """Return the OS process high-water RSS in decimal MB."""
    if sys.platform == "win32":
        import psutil

        return float(psutil.Process().memory_info().peak_wset) / 1_000_000
    if sys.platform.startswith("linux") or sys.platform == "darwin":
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return (
            float(value * (1024 if sys.platform.startswith("linux") else 1)) / 1_000_000
        )
    raise RuntimeError(f"OS peak RSS is unsupported on {sys.platform}")


def timing_values(
    anchor_ns: int,
    release_ns: int,
    start_ns: int,
    finish_ns: int,
    represented_s: float,
    support_start_s: float,
    support_end_s: float,
) -> dict[str, float]:
    """Validate clock ordering and compute actual delivery age on the replay clock."""
    if (
        not anchor_ns <= release_ns <= start_ns <= finish_ns
        or not math.isfinite(represented_s)
        or not support_start_s <= represented_s <= support_end_s
    ):
        raise ValueError("Invalid replay timing or represented instant")
    age_ms = (finish_ns - anchor_ns) / 1_000_000 - represented_s * 1000
    if age_ms < 0:
        raise ValueError("Delivery precedes represented instant")
    return {
        "delivery_elapsed_s": (finish_ns - anchor_ns) / 1e9,
        "release_jitter_ms": (start_ns - release_ns) / 1e6,
        "processing_ms": (finish_ns - start_ns) / 1e6,
        "latency_ms": age_ms,
    }


def process_frame(
    name: str,
    method: Any,
    values: np.ndarray,
    times: np.ndarray,
    fs: float,
    size: int,
) -> tuple[Any, float | None, float | None, bool, str]:
    """Reset state and process one full frame without exposing signal truth."""
    reset = getattr(method, "reset", None)
    if callable(reset):
        reset()
    else:
        method = build_method(name, fs, size)
    if isinstance(method, FFTPeakEstimator | GoertzelEstimator):
        midpoint = float((times[0] + times[-1]) / 2)
        result = method.update(PMU_Input(midpoint, tuple(values)))
    else:
        result = None
        for value, timestamp in zip(values, times, strict=True):
            result = method.update(float(value), float(timestamp))
    if isinstance(result, FrameTrackingEstimate):
        return (
            method,
            result.frequency_hz,
            result.represented_time_s,
            result.valid,
            "frame_output",
        )
    if isinstance(result, PMU_Output):
        return method, result.samples[0], result.timestamp, True, "frame_midpoint"
    if result is not None and hasattr(result, "frequency_hz"):
        return (
            method,
            result.frequency_hz,
            float(times[-1]),
            bool(result.valid),
            "last_sample",
        )
    return method, None, None, False, "no_output"


def process_acquired_pll_frame(
    tracker: PhaseFrameTracker,
    values: np.ndarray,
    times: np.ndarray,
    fs: float,
    size: int,
) -> tuple[float | None, float | None, bool, dict[str, Any]]:
    """Acquire the PLL once, then report the remaining samples without resetting it."""
    tracker.reset()
    estimator = tracker.estimator
    length = estimator.structural_latency_samples()
    if not 0 <= length <= size - 3:
        raise ValueError("PLL acquisition must leave at least three samples")
    acquisition_valid = 0
    for index in range(length):
        result = estimator.update(float(values[index]), float(times[index]))
        acquisition_valid += int(result.is_valid)
    shortened = PhaseFrameTracker(
        estimator,
        fs_hz=fs,
        window_s=(size - length) / fs,
        report_rate_hz=fs / size,
        voltage_base_v_rms=tracker.voltage_base_v_rms,
    )
    result_frame = None
    for index in range(length, size):
        result_frame = shortened.update(float(values[index]), float(times[index]))
    # The tracker records validity of every sample in its reporting window.
    invalid = [
        index + length for index, valid in enumerate(shortened._valid) if not valid
    ]
    details = {
        "acquisition_samples": length,
        "acquisition_valid_samples": acquisition_valid,
        "post_acquisition_samples": size - length,
        "post_acquisition_invalid_samples": len(invalid),
        "first_post_acquisition_invalid_sample": invalid[0] if invalid else None,
        "tracker_window_samples": shortened.window_samples,
        "fs_hz": fs,
        "report_rate_hz": fs / size,
    }
    if result_frame is None:
        return None, None, False, details
    return (
        result_frame.frequency_hz,
        result_frame.represented_time_s,
        bool(result_frame.valid and not invalid),
        details,
    )


def _worker(
    conn: Any,
    name: str,
    signal: np.ndarray,
    fs: float,
    size: int,
    pll_acquisition: bool,
) -> None:
    try:
        method = build_method(name, fs, size)
        times = np.arange(FRAMES * size, dtype=np.float64).reshape(FRAMES, size) / fs
        digest = signal_digest(signal)
        conn.send({"kind": "ready", "signal_sha256": digest})
        anchor = time.monotonic_ns()
        rows: list[dict[str, Any]] = []
        for index in range(FRAMES):
            release = anchor + round((index + 1) * size / fs * 1e9)
            while (remaining := release - time.monotonic_ns()) > 0:
                time.sleep(remaining / 1e9)
            start = time.monotonic_ns()
            row: dict[str, Any] = {
                "estimator": name,
                "scenario": "independent_200ms_frames",
                "frame": index,
                "signal_sha256": digest,
                "frame_sha256": signal_digest(signal[index]),
                "support_start_s": float(times[index, 0]),
                "support_end_s": float(times[index, -1]),
                "window_s": size / fs,
                "represented_s": None,
                "frequency_hz": None,
                "valid": False,
                "timestamp_convention": None,
                "latency_ms": None,
                "error": None,
            }
            try:
                if pll_acquisition and name == "SRF_PLL.phase":
                    frequency, represented, valid, acquisition = (
                        process_acquired_pll_frame(
                            method,
                            signal[index],
                            times[index],
                            fs,
                            size,
                        )
                    )
                    row["acquisition"] = acquisition
                    convention = "frame_output_after_pll_acquisition"
                else:
                    method, frequency, represented, valid, convention = process_frame(
                        name,
                        method,
                        signal[index],
                        times[index],
                        fs,
                        size,
                    )
                finish = time.monotonic_ns()
                row["timestamp_convention"] = convention
                if frequency is not None and math.isfinite(frequency):
                    row["frequency_hz"] = float(frequency)
                if represented is not None and math.isfinite(represented):
                    row["represented_s"] = float(represented)
                    row.update(
                        timing_values(
                            anchor,
                            release,
                            start,
                            finish,
                            represented,
                            row["support_start_s"],
                            row["support_end_s"],
                        ),
                    )
                row["valid"] = bool(
                    valid
                    and row["frequency_hz"] is not None
                    and row["represented_s"] is not None
                    and row["latency_ms"] is not None,
                )
                if not row["valid"]:
                    row["error"] = "missing or invalid estimator output"
                    if (
                        row.get("acquisition", {}).get(
                            "first_post_acquisition_invalid_sample",
                        )
                        is not None
                    ):
                        row["error"] = "invalid PLL sample after acquisition"
            except Exception as exc:  # Preserve every failed reading for review.
                finish = time.monotonic_ns()
                row["error"] = f"{type(exc).__name__}: {exc}"
            row["release_elapsed_s"] = (release - anchor) / 1e9
            row["finish_elapsed_s"] = (finish - anchor) / 1e9
            row["rss_peak_mb"] = peak_rss_mb()
            rows.append(row)
        conn.send({"kind": "result", "rows": rows})
    except Exception as exc:
        conn.send({"kind": "fatal", "error": f"{type(exc).__name__}: {exc}"})
    finally:
        conn.close()


def run_worker(
    name: str,
    signal: np.ndarray,
    fs: float,
    size: int,
    pll_acquisition: bool = False,
) -> dict[str, Any]:
    """Run one method in a fresh spawned process and retain startup failures."""
    context = mp.get_context("spawn")
    parent, child = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker,
        args=(child, name, signal, fs, size, pll_acquisition),
    )
    started = time.monotonic_ns()
    process.start()
    child.close()
    result: dict[str, Any] = {
        "estimator": name,
        "rows": [],
        "cold_start_ms": None,
        "error": None,
    }
    try:
        for expected in ("ready", "result"):
            if not parent.poll(180):
                raise TimeoutError(f"Worker timed out waiting for {expected}")
            message = parent.recv()
            if message.get("kind") != expected:
                raise RuntimeError(
                    message.get("error", f"Unexpected worker message: {message}"),
                )
            if expected == "ready":
                result["cold_start_ms"] = (time.monotonic_ns() - started) / 1e6
                if message["signal_sha256"] != signal_digest(signal):
                    raise ValueError("Worker signal digest mismatch")
            else:
                result["rows"] = message["rows"]
    except (EOFError, OSError, RuntimeError, TimeoutError, ValueError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        parent.close()
        process.join(timeout=10)
        if process.is_alive():
            process.terminate()
            process.join()
            result["error"] = result["error"] or "Worker did not exit"
        if process.exitcode != 0:
            result["error"] = result["error"] or f"Worker exit code {process.exitcode}"
    return result


def summarize(
    names: list[str],
    results: list[dict[str, Any]],
    suite: SuiteConfig,
) -> tuple[list[dict[str, Any]], bool]:
    """Require complete, valid paired readings before evaluating resource limits."""
    by_name = {result["estimator"]: result for result in results}
    if len(by_name) != len(results) or set(by_name) - set(names):
        raise ValueError("Duplicate or unexpected method results")
    identities = {
        (row.get("frame"), row.get("signal_sha256"), row.get("frame_sha256"))
        for result in results
        for row in result.get("rows", [])
    }
    paired = not (
        len({identity[1] for identity in identities}) > 1
        or any(
            len({identity[2] for identity in identities if identity[0] == frame}) > 1
            for frame in range(FRAMES)
        )
    )
    summaries: list[dict[str, Any]] = []
    for name in names:
        result = by_name.get(name, {})
        rows = result.get("rows", [])
        complete = (
            len(rows) == FRAMES
            and [row.get("frame") for row in rows] == list(range(FRAMES))
            and all(row.get("estimator") == name for row in rows)
            and len({row.get("signal_sha256") for row in rows}) == 1
        )
        valid = (
            paired
            and complete
            and not result.get("error")
            and all(
                row.get("valid") is True
                and isinstance(row.get("frequency_hz"), float)
                and math.isfinite(row["frequency_hz"])
                and isinstance(row.get("latency_ms"), float)
                and math.isfinite(row["latency_ms"])
                and isinstance(row.get("rss_peak_mb"), float)
                and math.isfinite(row["rss_peak_mb"])
                for row in rows
            )
        )
        rss_available = complete and all(
            isinstance(row.get("rss_peak_mb"), float)
            and math.isfinite(row["rss_peak_mb"])
            for row in rows
        )
        summaries.append(
            {
                "estimator": name,
                "scenario": suite.scenarios[0].id,
                "window_s": 0.2 if complete else None,
                "latency_ms_p95": (
                    float(np.percentile([row["latency_ms"] for row in rows], 95))
                    if valid
                    else None
                ),
                "rss_peak_mb": (
                    max(row["rss_peak_mb"] for row in rows) if rss_available else None
                ),
                "readings": len(rows),
                "valid_readings": sum(row.get("valid") is True for row in rows),
                "cold_start_ms": result.get("cold_start_ms"),
                "first_failure_frame": next(
                    (row.get("frame") for row in rows if not row.get("valid")),
                    None,
                ),
                "first_failure_reason": next(
                    (row.get("error") for row in rows if not row.get("valid")),
                    None,
                ),
                "error": result.get("error")
                or (
                    "Unpaired signals"
                    if not paired
                    else None if valid else "Incomplete or invalid readings"
                ),
            },
        )
    import pandas as pd

    fairness = evaluate_fairness(pd.DataFrame(summaries), suite.budgets)
    records = (
        fairness.details.astype(object)
        .where(pd.notna(fairness.details), None)
        .to_dict("records")
    )
    return records, fairness.passed and all(row["error"] is None for row in records)


def run(output: Path, *, pll_acquisition: bool = False) -> bool:
    suite = load_suite(SUITE)
    fs, size, nominal, seed = validate_suite(suite)
    names = method_names()
    signal = make_signal(fs, size, nominal, seed)
    results = [run_worker(name, signal, fs, size, pll_acquisition) for name in names]
    summaries, passed = summarize(names, results, suite)
    report = {
        "protocol": suite.name,
        "suite_sha256": suite.sha256,
        "signal_sha256": signal_digest(signal),
        "frames": FRAMES,
        "fs_hz": fs,
        "samples_per_frame": size,
        "seed": seed,
        "threads_per_library": 1,
        "passed": passed,
        "summary": summaries,
        "variant": "pll_acquisition" if pll_acquisition else "full_frame_reset",
        "methods": results,
    }
    with new_directory(output) as stage:
        (stage / "report.json").write_text(
            json.dumps(report, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        with (stage / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(summaries[0]))
            writer.writeheader()
            writer.writerows(summaries)
        readings = [row for result in results for row in result["rows"]]
        with (stage / "readings.csv").open("w", encoding="utf-8", newline="") as stream:
            fields = sorted({key for row in readings for key in row})
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(
                {
                    key: (
                        json.dumps(value, sort_keys=True)
                        if isinstance(value, dict)
                        else value
                    )
                    for key, value in row.items()
                }
                for row in readings
            )
    return passed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--pll-acquisition", action="store_true")
    args = parser.parse_args()
    output = args.output or Path(
        (
            "artifacts/fairness-v1-acquired"
            if args.pll_acquisition
            else "artifacts/fairness-v1"
        ),
    )
    passed = run(output, pll_acquisition=args.pll_acquisition)
    print(f"Resource trial {'PASS' if passed else 'FAIL'}: {output}")
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
