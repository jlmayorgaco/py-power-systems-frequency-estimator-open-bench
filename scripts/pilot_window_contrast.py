"""Run a synthetic, non-reserved paired window-contrast pilot."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist, stdev
from typing import Any

import numpy as np

from openfreqbench.core.registry import EstimatorRegistry
from openfreqbench.scenarios.g2.e1_freq_step import G2_E1_FreqStep
from openfreqbench.stats.paired_contrasts import paired_window_contrasts

SEEDS = tuple(range(310001, 310017))
FS_HZ = 10_000.0
NOMINAL_HZ = 60.0
STEP_AT_S = 0.5
NOISE_SIGMA_PU = 0.01
COVERAGE_MINIMUM = 0.95
PRACTICAL_MARGIN_HZ = 0.1
FAMILY_ALPHA = 0.05
TARGET_POWER = 0.80
N_BOOTSTRAPS = 10_000
WINDOWS = {
    "1cycle": (STEP_AT_S, STEP_AT_S + 1.0 / NOMINAL_HZ),
    "100ms": (STEP_AT_S, STEP_AT_S + 0.1),
}
METHODS = ("EKF_Freq", "ZeroCrossing")


def _sha256(*arrays: np.ndarray) -> str:
    digest = hashlib.sha256()
    for array in arrays:
        values = np.ascontiguousarray(array, dtype="<f8")
        digest.update(str(values.shape).encode("ascii"))
        digest.update(values.tobytes())
    return digest.hexdigest()


def _trace(
    seed: int,
    sign: int,
    noise: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    scenario = G2_E1_FreqStep(
        fs_hz=FS_HZ,
        T_s=0.8,
        f1_hz=NOMINAL_HZ,
        f2_hz=NOMINAL_HZ + float(sign),
        step_frac=STEP_AT_S / 0.8,
        seed=seed,
    ).build()
    voltage = np.asarray(scenario.v[:, 0] + noise, dtype=float)
    identity = _sha256(scenario.t, voltage, scenario.f_true)
    return scenario.t, voltage, scenario.f_true, identity


def run_pilot() -> list[dict[str, Any]]:
    """Run both methods on each seed's shared noise realization and step signs."""
    rows: list[dict[str, Any]] = []
    sample_count = round(0.8 * FS_HZ)
    for seed in SEEDS:
        noise = np.random.default_rng(seed).normal(0.0, NOISE_SIGMA_PU, sample_count)
        for sign in (-1, 1):
            time_s, voltage, truth_hz, signal_sha256 = _trace(seed, sign, noise)
            for method in METHODS:
                estimator = EstimatorRegistry.build(method)
                estimator.reconfigure({"fs": FS_HZ})
                estimate_hz = np.full(sample_count, np.nan)
                valid = np.zeros(sample_count, dtype=bool)
                for index, (sample, timestamp) in enumerate(zip(voltage, time_s)):
                    output = estimator.update(float(sample), float(timestamp))
                    estimate_hz[index] = float(output.frequency_hz)
                    valid[index] = bool(
                        output.valid and math.isfinite(output.frequency_hz),
                    )
                for window, (start_s, end_s) in WINDOWS.items():
                    selected_window = (time_s >= start_s) & (time_s < end_s)
                    selected = selected_window & valid
                    coverage = float(np.count_nonzero(selected)) / max(
                        1.0,
                        float(np.count_nonzero(selected_window)),
                    )
                    errors = estimate_hz[selected] - truth_hz[selected]
                    rows.append(
                        {
                            "seed": seed,
                            "sign": sign,
                            "window": window,
                            "method": method,
                            "scenario": f"G2_E1_FreqStep_60_to_{60 + sign}",
                            "status": (
                                "ok"
                                if coverage >= COVERAGE_MINIMUM and errors.size
                                else "coverage_failed"
                            ),
                            "coverage": coverage,
                            "rmse_hz": (
                                float(np.sqrt(np.mean(errors**2)))
                                if errors.size
                                else None
                            ),
                            "bias_hz": float(np.mean(errors)) if errors.size else None,
                            "n_score": int(np.count_nonzero(selected_window)),
                            "n_valid": int(np.count_nonzero(selected)),
                            "signal_sha256": signal_sha256,
                        },
                    )
    validate_pilot_rows(rows, SEEDS)
    return rows


def validate_pilot_rows(rows: list[dict[str, Any]], seeds: tuple[int, ...]) -> None:
    """Require eight paired observations per seed and unique sign/seed signals."""
    expected = {
        (sign, window, method)
        for sign in (-1, 1)
        for window in WINDOWS
        for method in METHODS
    }
    hashes: set[str] = set()
    for seed in seeds:
        current = [row for row in rows if row.get("seed") == seed]
        observed = {
            (row.get("sign"), row.get("window"), row.get("method")) for row in current
        }
        if len(current) != 8 or observed != expected:
            raise ValueError(
                f"Seed {seed} must contain exactly 8 distinct sign/window/method rows",
            )
        for sign in (-1, 1):
            sign_rows = [row for row in current if row["sign"] == sign]
            sign_hashes = {row.get("signal_sha256") for row in sign_rows}
            if len(sign_hashes) != 1:
                raise ValueError(
                    f"Signal identity is not paired within seed {seed}, sign {sign}",
                )
            signal_hash = next(iter(sign_hashes))
            if not isinstance(signal_hash, str) or not signal_hash:
                raise ValueError(f"Signal hash is missing for seed {seed}, sign {sign}")
            hashes.add(signal_hash)
    if len(hashes) != 2 * len(seeds):
        raise ValueError("Every seed/sign pair must have a unique signal hash")


def _primary_seed_contrasts(rows: list[dict[str, Any]]) -> list[float]:
    lookup = {
        (row["seed"], row["sign"], row["window"], row["method"]): row for row in rows
    }
    contrasts = []
    for seed in SEEDS:
        by_sign = []
        for sign in (-1, 1):
            cells = {
                (window, method): lookup[(seed, sign, window, method)]
                for window in WINDOWS
                for method in METHODS
            }
            if any(
                cell["status"] != "ok" or cell["coverage"] < COVERAGE_MINIMUM
                for cell in cells.values()
            ):
                break
            if len({cell["signal_sha256"] for cell in cells.values()}) != 1:
                break
            a_delta = (
                cells[("100ms", "EKF_Freq")]["rmse_hz"]
                - cells[("1cycle", "EKF_Freq")]["rmse_hz"]
            )
            b_delta = (
                cells[("100ms", "ZeroCrossing")]["rmse_hz"]
                - cells[("1cycle", "ZeroCrossing")]["rmse_hz"]
            )
            by_sign.append(float(a_delta - b_delta))
        if len(by_sign) == 2:
            contrasts.append(float(np.mean(by_sign)))
    return contrasts


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    contrast = paired_window_contrasts(
        rows,
        list(SEEDS),
        coverage_minimum=COVERAGE_MINIMUM,
        margin_hz=PRACTICAL_MARGIN_HZ,
        bootstrap_seed=20261215,
        n_resamples=N_BOOTSTRAPS,
    )
    seed_contrasts = _primary_seed_contrasts(rows)
    sd = stdev(seed_contrasts) if len(seed_contrasts) >= 2 else None
    adjusted_alpha = FAMILY_ALPHA / 3.0
    n_estimate = None
    if sd is not None and sd > 0:
        z_critical = NormalDist().inv_cdf(1.0 - adjusted_alpha / 2.0)
        z_power = NormalDist().inv_cdf(TARGET_POWER)
        n_estimate = math.ceil(((z_critical + z_power) * sd / PRACTICAL_MARGIN_HZ) ** 2)
    return {
        "protocol": {
            "id": "OFB-FREQ-STEP-WINDOW-PILOT",
            "version": 1,
            "seeds": list(SEEDS),
            "nominal_hz": NOMINAL_HZ,
            "sample_rate_hz": FS_HZ,
            "step_s": STEP_AT_S,
            "step_values_hz": [59.0, 61.0],
            "noise_sigma_pu": NOISE_SIGMA_PU,
            "same_noise_per_seed_across_signs_and_methods": True,
            "windows_s": {key: list(value) for key, value in WINDOWS.items()},
            "coverage_minimum": COVERAGE_MINIMUM,
            "practical_margin_hz": PRACTICAL_MARGIN_HZ,
            "family_alpha": FAMILY_ALPHA,
            "multiplicity": "Bonferroni over pooled and two sign-specific contrasts",
            "target_power": TARGET_POWER,
            "independent_sampling_unit": "seed; signs averaged within seed",
        },
        "n_planned_seed_clusters": len(SEEDS),
        "n_complete_seed_clusters": len(seed_contrasts),
        "seed_cluster_contrast_sd_hz": sd,
        "sample_size_estimate": n_estimate,
        "sample_size_status": (
            "estimated_from_nonreserved_pilot" if n_estimate else "not_estimable"
        ),
        "paired_contrast": contrast,
        "rows": rows,
        "confirmatory": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        default=Path("artifacts/pilot-window-contrast-16seeds.csv"),
    )
    parser.add_argument(
        "--json",
        type=Path,
        default=Path("artifacts/pilot-window-contrast-16seeds.json"),
    )
    args = parser.parse_args()
    if args.csv.exists() or args.json.exists():
        raise SystemExit("Refusing to overwrite existing pilot artifacts")
    rows = run_pilot()
    result = summarize(rows)
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with args.json.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "rows"},
            indent=2,
            allow_nan=False,
        ),
    )


if __name__ == "__main__":
    main()
