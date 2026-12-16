"""Validate archived hybrid records and report descriptive post hoc bounds."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import linprog

METHODS = ("FFTPeak", "SRF_PLL", "EKF_Freq")
OFFSETS = (-0.8, -0.3, 0.3, 0.8)
SLOPES = (-2.0, 0.0, 2.0)
STARTS = {
    "adaptive": {10: 961001, 20: 962001, 30: 963001},
    "ramp": {10: 981001, 20: 982001, 30: 983001},
}
DEFAULT_RECORDS = Path(__file__).resolve().parents[1] / "docs/next/validation/records"


def _number(row: dict[str, str], field: str) -> float:
    try:
        value = float(row[field])
    except (KeyError, ValueError) as exc:
        raise ValueError(f"missing or invalid {field}") from exc
    if not math.isfinite(value):
        raise ValueError(f"non-finite {field}")
    return value


def load_records(path: Path, study: str) -> list[dict[str, Any]]:
    """Validate the complete registered holdout and return numeric records."""
    if study not in STARTS:
        raise ValueError("unknown study")
    count = 32 if study == "adaptive" else 48
    expected = {
        start + i: (snr, i)
        for snr, start in STARTS[study].items()
        for i in range(count)
    }
    result: list[dict[str, Any]] = []
    seen: set[int] = set()
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames
        if not headers or len(headers) != len(set(headers)):
            raise ValueError(f"{path.name}: missing or duplicate header")
        for line, row in enumerate(reader, start=2):
            try:
                if None in row or None in row.values():
                    raise ValueError("incorrect number of fields")
                seed = int(row["seed"])
                if seed in seen or seed not in expected:
                    raise ValueError("duplicate or unexpected seed")
                seen.add(seed)
                snr, index = expected[seed]
                offset = (
                    OFFSETS[index % 4] if study == "adaptive" else OFFSETS[index // 12]
                )
                slope = None if study == "adaptive" else SLOPES[(index // 4) % 3]
                if _number(row, "design_snr_db") != snr:
                    raise ValueError("incorrect design SNR")
                truth = _number(row, "true_frequency_hz")
                if not math.isclose(truth, 60.0 + offset, rel_tol=0, abs_tol=1e-10):
                    raise ValueError("incorrect frequency for seed")
                if slope is None:
                    if row["true_slope_hz_s"] or row["observed_rocof_hz_s"]:
                        raise ValueError("unexpected ramp values in stationary record")
                elif _number(row, "true_slope_hz_s") != slope:
                    raise ValueError("incorrect slope for seed")
                else:
                    _number(row, "observed_rocof_hz_s")
                if not math.isclose(
                    _number(row, "represented_time_s"),
                    0.74995,
                    rel_tol=0,
                    abs_tol=1e-10,
                ):
                    raise ValueError("incorrect represented time")
                estimated_snr = _number(row, "estimated_snr_db")
                if not 5 <= estimated_snr <= 35:
                    raise ValueError("estimated SNR outside calibrated range")
                band = 10 if estimated_snr < 15 else 20 if estimated_snr < 25 else 30
                if _number(row, "band_db") != band:
                    raise ValueError("inconsistent estimated SNR band")
                raw = [_number(row, f"{method}_hz") for method in METHODS]
                corrected = [
                    _number(row, f"{method}_corrected_hz") for method in METHODS
                ]
                weights = [_number(row, f"{method}_weight") for method in METHODS]
                if min(weights) < 0 or not math.isclose(
                    sum(weights),
                    1.0,
                    rel_tol=0,
                    abs_tol=1e-9,
                ):
                    raise ValueError("weights must be nonnegative and sum to one")
                blend = _number(row, "blend_hz")
                if not math.isclose(
                    blend,
                    float(np.dot(weights, corrected)),
                    rel_tol=0,
                    abs_tol=1e-9,
                ):
                    raise ValueError("blend differs from weighted corrected estimates")
                if study == "ramp" and not math.isclose(
                    _number(row, "uniform_hz"),
                    float(np.mean(corrected)),
                    rel_tol=0,
                    abs_tol=1e-9,
                ):
                    raise ValueError("uniform blend differs from corrected mean")
                result.append(
                    {
                        "seed": seed,
                        "snr": snr,
                        "truth": truth,
                        "slope": slope,
                        "raw": raw,
                        "corrected": corrected,
                        "blend": blend,
                    },
                )
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{path.name} line {line}: {exc}") from exc
    if seen != set(expected):
        raise ValueError(
            f"{path.name}: missing {len(set(expected) - seen)} holdout records",
        )
    return result


def fixed_convex_bound(errors: NDArray[np.float64]) -> float:
    """Return minimum empirical MAE for fixed convex weights using labels."""
    values = np.asarray(errors, dtype=float)
    if (
        values.ndim != 2
        or values.shape[0] == 0
        or values.shape[1] != 3
        or not np.isfinite(values).all()
    ):
        raise ValueError("errors must be a nonempty finite N-by-3 matrix")
    scale = float(np.max(np.abs(values)))
    if scale == 0:
        return 0.0
    values = values / scale
    n = len(values)
    objective = np.r_[np.zeros(3), np.ones(n) / n]
    constraints = np.vstack((np.c_[values, -np.eye(n)], np.c_[-values, -np.eye(n)]))
    solution = linprog(
        objective,
        A_ub=constraints,
        b_ub=np.zeros(2 * n),
        A_eq=np.array([[1.0, 1.0, 1.0] + [0.0] * n]),
        b_eq=[1.0],
        bounds=[(0.0, None)] * (n + 3),
        method="highs",
    )
    if not solution.success:
        raise ValueError(f"linear program failed: {solution.message}")
    return float(solution.fun * scale)


def _gain(reference: float, value: float) -> float | None:
    return (reference - value) / reference if reference > 0 else None


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Separate recorded performance from label-based fixed-weight bounds."""
    if not records:
        raise ValueError("at least one record is required")
    truth = np.asarray([r["truth"] for r in records])
    blend_mae = float(
        np.mean(np.abs(np.asarray([r["blend"] for r in records]) - truth)),
    )
    recorded: dict[str, Any] = {"blend_mae_hz": blend_mae}
    post_hoc: dict[str, Any] = {}
    for kind in ("raw", "corrected"):
        errors = np.asarray([r[kind] for r in records]) - truth[:, None]
        maes = np.mean(np.abs(errors), axis=0)
        best = float(np.min(maes))
        correlation = None
        if np.std(errors[:, 1]) > 0 and np.std(errors[:, 2]) > 0:
            correlation = float(np.corrcoef(errors[:, 1], errors[:, 2])[0, 1])
        bound = fixed_convex_bound(errors)
        recorded[kind] = {
            "individual_mae_hz": dict(zip(METHODS, map(float, maes), strict=True)),
            "best_method": METHODS[int(np.argmin(maes))],
            "blend_gain_vs_best": _gain(best, blend_mae),
        }
        post_hoc[kind] = {
            "minimum_fixed_convex_mae_hz": bound,
            "maximum_gain_vs_best_individual": _gain(best, bound),
            "pll_ekf_error_correlation": correlation,
        }
    return {
        "records": len(records),
        "recorded": recorded,
        "post_hoc_fixed_convex_bound": post_hoc,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records-dir", type=Path, default=DEFAULT_RECORDS)
    parser.add_argument("--study", choices=("adaptive", "ramp", "all"), default="all")
    args = parser.parse_args()
    studies = ("adaptive", "ramp") if args.study == "all" else (args.study,)
    try:
        output = {}
        for study in studies:
            records = load_records(args.records_dir / f"hybrid-{study}.csv", study)
            output[study] = {
                str(snr): summarize([r for r in records if r["snr"] == snr])
                for snr in STARTS[study]
            }
        print(json.dumps(output, indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
