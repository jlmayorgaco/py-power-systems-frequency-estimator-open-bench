"""Reproduce the registered phase study or audit its per-record CSV with --audit."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from scripts.study_hybrid_ramp import OFFSETS, SLOPES, _fft_frame, make_record

from openfreqbench.estimators.hybrid_adaptive import METHODS, snr_band
from openfreqbench.estimators.hybrid_phase import (
    BLOCK_TIMES_S,
    CENTER_S,
    FS_HZ,
    PhaseBand,
    PhaseFusionEstimator,
    PhaseHistory,
    Vector,
    observe,
)

BANDS = (10, 20, 30)
HISTORY = tuple(f"history_{name}" for name in METHODS)
WEIGHTS = tuple(f"weight_{name}" for name in METHODS)
SCORES = (*METHODS, *HISTORY, "uniform", "fusion")
Case = tuple[int, int, float, float]
Row = dict[str, Any]


def schedule(calibration: bool) -> list[Case]:
    """Generate the fixed seed schedule in offset, slope, replicate order."""
    start, n = (9100000, 12) if calibration else (9200000, 48)
    return [
        (start + 1000 * snr + i, snr, OFFSETS[i // (3 * n)], SLOPES[(i // n) % 3])
        for snr in BANDS
        for i in range(12 * n)
    ]


def _measure(case: Case) -> tuple[PhaseHistory | None, float | None, str]:
    try:
        _, voltage = make_record(*case)
        history = observe(voltage, fs_hz=FS_HZ)
        fft = _fft_frame(voltage)
        if not fft.valid or fft.frequency_hz is None:
            raise ValueError("invalid FFTPeak")
        return history, fft.frequency_hz, ""
    except (ValueError, ArithmeticError, np.linalg.LinAlgError) as error:
        return None, None, str(error)


def reference(case: Case) -> Vector:
    """Generator phase at block centers, for calibration only."""
    seed, _, offset, slope = case
    initial = np.random.default_rng(seed).uniform(0.0, 2.0 * np.pi)
    return np.asarray(
        initial / (2 * np.pi)
        + offset * BLOCK_TIMES_S
        + 0.5 * slope * ((BLOCK_TIMES_S - CENTER_S) ** 2 - CENTER_S**2),
        dtype=float,
    )


def run(output: Path, workers: int) -> Path:
    """Fit on the calibration split and retain all attempted evaluation records."""
    output.mkdir(parents=True, exist_ok=False)
    by_band: dict[int, list[tuple[PhaseHistory, Vector]]] = {key: [] for key in BANDS}
    failures = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        calibration = schedule(True)
        for case, (history, _, failure) in zip(
            calibration,
            pool.map(_measure, calibration, chunksize=3),
            strict=True,
        ):
            if history is None:
                failures.append((case, failure))
            else:
                by_band[snr_band(history.snr_db)].append((history, reference(case)))
        if failures:
            (output / "failures.json").write_text(json.dumps(failures), encoding="utf-8")
            raise ValueError("calibration failed, see failures.json")
        bands = {key: PhaseBand.fit(group) for key, group in by_band.items()}
        model = PhaseFusionEstimator(bands)
        fitted = {
            k: {
                "records": len(by_band[k]),
                "coefficients": b.coefficients.tolist(),
                "moment": b.moment.tolist(),
            }
            for k, b in bands.items()
        }
        (output / "bands.json").write_text(
            json.dumps(fitted, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        target = output / "hybrid-phase.csv"
        tests = schedule(False)
        with target.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                [
                    "seed",
                    "snr_db",
                    "offset_hz",
                    "slope_hz_s",
                    "failure",
                    "observed_db",
                    *SCORES,
                    *WEIGHTS,
                ],
            )
            for case, (history, fft, failure) in zip(
                tests,
                pool.map(_measure, tests, chunksize=3),
                strict=True,
            ):
                if history is not None:
                    try:
                        prediction = model.fuse(history)
                        writer.writerow(
                            [
                                *case,
                                "",
                                history.snr_db,
                                fft,
                                *history.final_tracker_hz,
                                *prediction.individual_hz,
                                prediction.uniform_hz,
                                prediction.frequency_hz,
                                *prediction.weights,
                            ],
                        )
                        continue
                    except (ValueError, ArithmeticError, np.linalg.LinAlgError) as error:
                        failure = str(error)
                writer.writerow(
                    [*case, failure or "invalid record", *([""] * (1 + len(SCORES) + 3))],
                )
    return target


def summarize(errors: Vector) -> Row:
    """Calculate paired MAEs in Hz and gains against reselected controls."""
    means = np.mean(errors, axis=0)
    return {
        "records": len(errors),
        "mae_hz": dict(zip(SCORES, means.tolist(), strict=True)),
        "gain_raw": float(1 - means[-1] / min(means[:3])) if min(means[:3]) > 0 else None,
        "gain_history": float(1 - means[-1] / min(means[3:6])) if min(means[3:6]) > 0 else None,
    }


def intervals(errors: Vector, snr: int) -> Row:
    """Resample within each cell, keeping method columns paired."""
    rng = np.random.default_rng(9300000 + snr)
    cells = errors.reshape(12, 48, len(SCORES))
    gains = []
    for _ in range(50):
        idx = rng.integers(48, size=(100, 12, 48))
        means = cells[np.arange(12)[None, :, None], idx].mean(axis=(1, 2))
        best = np.column_stack([means[:, :3].min(axis=1), means[:, 3:6].min(axis=1)])
        if np.any(best <= 0):
            raise ValueError("undefined bootstrap denominator")
        gains.append(1 - means[:, -1:] / best)
    limits = np.percentile(np.vstack(gains), [2.5, 97.5], axis=0)
    return {"raw": limits[:, 0].tolist(), "history": limits[:, 1].tolist()}


def audit(path: Path) -> dict[int, Row]:
    """Fail closed on incomplete, misaligned or nonphysical predictions."""
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    groups: dict[int, list[list[float]]] = {key: [] for key in BANDS}
    for row, case in zip(rows, schedule(False), strict=True):
        seed, snr, offset, _slope = case
        if (
            int(row["seed"]),
            int(row["snr_db"]),
            float(row["offset_hz"]),
            float(row["slope_hz_s"]),
        ) != case:
            raise ValueError(f"case mismatch at {seed}")
        if row["failure"]:
            continue
        snr_band(float(row["observed_db"]))
        weights = np.array([float(row[key]) for key in WEIGHTS])
        if not np.all(weights >= 0) or abs(weights.sum() - 1) > 1e-12:
            raise ValueError(f"invalid weights at {seed}")
        predicted = np.array([float(row[key]) for key in SCORES])
        if not np.all((predicted >= 40) & (predicted <= 80)):
            raise ValueError(f"invalid frequency at {seed}")
        groups[snr].append(np.abs(predicted - (60 + offset)).tolist())
    results = {}
    for snr, observations in groups.items():
        missing = 576 - len(observations)
        result: Row = {"failures": missing, "meets_target": False}
        if not missing:
            errors = np.array(observations)
            result.update(summarize(errors))
            result["ci95"] = intervals(errors, snr)
            result["by_slope"] = {
                str(s): summarize(errors.reshape(4, 3, 48, -1)[:, j].reshape(-1, len(SCORES)))
                for j, s in enumerate(SLOPES)
            }
            result["meets_target"] = result["gain_raw"] is not None and result["gain_raw"] >= 0.05
        results[snr] = result
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--audit", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    path = args.audit or run(args.output, args.workers)
    report = audit(path)
    print(json.dumps(report, allow_nan=False, indent=2))
    if not all(group["meets_target"] for group in report.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
