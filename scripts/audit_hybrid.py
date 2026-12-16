"""Independently score a complete locked hybrid holdout, including paired intervals."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

METHODS = ("FFTPeak", "SRF_PLL", "EKF_Freq")
BANDS = (10, 20, 30)
OFFSETS = (-0.8, -0.3, 0.3, 0.8)


def _number(value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
    ):
        raise ValueError("Expected a finite measurement")
    return float(value)


def _verify_record(row: dict[str, Any], snr: int, offset: float) -> list[float]:
    if (
        row["design_snr_db"] != snr
        or row["offset_hz"] != offset
        or row["true_frequency_hz"] != 60 + offset
        or row["represented_time_s"] != 0.74995
        or set(row["methods"]) != set(METHODS)
    ):
        raise ValueError("Record disagrees with the locked protocol")
    errors = []
    for name in METHODS:
        estimate = row["methods"][name]
        if estimate["valid"] is not True:
            raise ValueError(f"Incomplete coverage for {name}")
        errors.append(abs(_number(estimate["frequency_hz"]) - (60 + offset)))
    return errors


def _summarize(errors: list[list[float]], snr: int) -> dict[str, Any]:
    # Pairs remain together. Each offset retains the original number of records.
    data = np.asarray(errors, dtype=float)
    means = data.mean(axis=0)
    best = int(np.argmin(means[:-1]))
    if means[best] <= 0.0:
        raise ValueError("Relative gain is undefined against a zero-error control")
    gain = 1 - means[-1] / means[best]
    rng = np.random.default_rng(912100 + snr)
    blocks = data.reshape(-1, len(OFFSETS), len(METHODS) + 1)
    index = rng.integers(0, len(blocks), size=(5000, len(blocks), len(OFFSETS)))
    replicates = blocks[index, np.arange(len(OFFSETS))].mean(axis=(1, 2))
    denominator = replicates[:, :-1].min(axis=1)
    if (denominator <= 0).any():
        raise ValueError("Zero MAE in a resampled control")
    ci = np.quantile(1 - replicates[:, -1] / denominator, [0.025, 0.975])
    return {
        "n": len(data),
        "best": METHODS[best],
        "mae_hz": dict(zip((*METHODS, "blend"), means.tolist(), strict=True)),
        "gain": float(gain),
        "paired_percentile_95": ci.tolist(),
        "passes": bool(gain >= 0.05),
    }


def audit(study: dict[str, Any]) -> dict[str, Any]:
    """Recompute gains from predictions, rejecting missing or duplicated records."""
    if study.get("status") != "completed" or set(study["holdout_records"]) != {
        "10",
        "20",
        "30",
    }:
        raise ValueError("Expected all three noise levels")
    calibration = study["calibration_records"]
    expected = [
        (snr, 951001 + i * 1000 + j, OFFSETS[j % 4])
        for i, snr in enumerate(BANDS)
        for j in range(32)
    ]
    if len(calibration) != len(expected):
        raise ValueError("Unexpected calibration count")
    for row, (snr, seed, offset) in zip(calibration, expected, strict=True):
        if row["seed"] != seed:
            raise ValueError("Unexpected calibration seed")
        _verify_record(row, snr, offset)
    result = {}
    for i, snr in enumerate(BANDS):
        key = str(snr)
        rows = study["holdout_records"][key]
        if len(rows) != 32:
            raise ValueError("Expected 32 held-out records per level")
        errors = []
        for j, row in enumerate(rows):
            if row["seed"] != 961001 + i * 1000 + j:
                raise ValueError("Unexpected evaluation seed")
            offset = OFFSETS[j % 4]
            raw = _verify_record(row, snr, offset)
            blend = row["blend"]
            if blend["valid"] is not True:
                raise ValueError("Incomplete hybrid coverage")
            weights = blend["weights"]
            if (
                set(weights) != set(METHODS)
                or any(_number(w) < 0 for w in weights.values())
                or not math.isclose(sum(weights.values()), 1, abs_tol=1e-10)
            ):
                raise ValueError("Invalid weights")
            predicted = sum(
                weights[m] * _number(row["methods"][m]["corrected_frequency_hz"])
                for m in METHODS
            )
            delivered = _number(blend["frequency_hz"])
            if not math.isclose(predicted, delivered, rel_tol=0, abs_tol=1e-10):
                raise ValueError(
                    "Blend does not match calibrated predictions and weights",
                )
            errors.append([*raw, abs(delivered - (60 + offset))])
        band = _summarize(errors, snr)
        if not math.isclose(
            band["gain"],
            _number(study["summaries"][key]["gain_vs_best_raw"]),
            abs_tol=1e-10,
        ):
            raise ValueError("Reported gain disagrees with predictions")
        result[key] = band
    return {"bands": result, "passes": all(b["passes"] for b in result.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-gain", action="store_true")
    args = parser.parse_args()
    report = audit(json.loads(args.study.read_text(encoding="utf8")))
    text = json.dumps(report, indent=2, allow_nan=False)
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(text + "\n")
    print(text)
    raise SystemExit(1 if args.require_gain and not report["passes"] else 0)
