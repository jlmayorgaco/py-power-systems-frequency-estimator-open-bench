"""Validate portable method extracts and compare labeled estimator objects."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

REQUIRED_METADATA = (
    "case_id",
    "method_id",
    "implementation_id",
    "nominal_hz",
    "fs_hz",
    "parameters",
    "units",
    "provenance",
    "code_sha256",
    "mask_available",
)


def validate_extract(record: dict[str, Any]) -> list[str]:
    """Return missing or invalid metadata instead of silently accepting it."""
    issues = [f"missing:{key}" for key in REQUIRED_METADATA if key not in record]
    if issues:
        return issues
    for key in ("nominal_hz", "fs_hz"):
        try:
            value = float(record[key])
            if not math.isfinite(value) or value <= 0:
                issues.append(f"invalid:{key}")
        except (TypeError, ValueError):
            issues.append(f"invalid:{key}")
    if not isinstance(record["parameters"], dict):
        issues.append("invalid:parameters")
    if not isinstance(record["provenance"], dict) or any(
        not record["provenance"].get(key) for key in ("repository", "revision", "path")
    ):
        issues.append("missing_or_invalid:provenance")
    units = record["units"]
    for key in ("time", "voltage", "frequency"):
        if (
            not isinstance(units, dict)
            or not isinstance(units.get(key), str)
            or not units[key].strip()
        ):
            issues.append(f"missing_or_empty_unit:{key}")
    if (
        not isinstance(record["code_sha256"], str)
        or len(record["code_sha256"]) != 64
        or any(char not in "0123456789abcdef" for char in record["code_sha256"].lower())
    ):
        issues.append("missing_or_invalid:code_sha256")
    if record["mask_available"] is not True:
        issues.append("missing:validity_mask")
    for key in ("time_s", "voltage_pu", "reference_hz", "estimate_hz", "valid"):
        if key not in record:
            issues.append(f"missing:{key}")
    if not issues:
        times = np.asarray(record["time_s"], dtype=float)
        if (
            times.ndim != 1
            or not np.all(np.isfinite(times))
            or (
                times.size > 1
                and not np.allclose(
                    np.diff(times),
                    1.0 / float(record["fs_hz"]),
                    rtol=0,
                    atol=1e-12,
                )
            )
        ):
            issues.append("invalid:time_vector")
        if not all(isinstance(value, bool | np.bool_) for value in record["valid"]):
            issues.append("invalid:validity_mask_values")
        lengths = {
            len(record[key])
            for key in ("time_s", "voltage_pu", "reference_hz", "estimate_hz", "valid")
        }
        if len(lengths) != 1:
            issues.append("invalid:vector_length_mismatch")
    return issues


def _first_disagreement(
    left: list[Any],
    right: list[Any],
    *,
    tolerance: float = 0.0,
) -> dict[str, Any] | None:
    for index in range(max(len(left), len(right))):
        a = left[index] if index < len(left) else None
        b = right[index] if index < len(right) else None
        if a is None or b is None:
            return {"index": index, "left": a, "right": b}
        if isinstance(a, bool | np.bool_) or isinstance(b, bool | np.bool_):
            differs = bool(a) != bool(b)
        elif not (math.isfinite(float(a)) and math.isfinite(float(b))):
            differs = not (math.isnan(float(a)) and math.isnan(float(b)))
        else:
            differs = abs(float(a) - float(b)) > tolerance
        if differs:
            return {"index": index, "left": a, "right": b}
    return None


def _error_by_region(
    record: dict[str, Any],
    regions: dict[str, tuple[int, int]],
) -> dict[str, dict[str, Any]]:
    estimate = np.asarray(record["estimate_hz"], dtype=float)
    truth = np.asarray(record["reference_hz"], dtype=float)
    mask = np.asarray(record["valid"], dtype=bool)
    output = {}
    for name, (start, stop) in regions.items():
        indices = np.arange(len(estimate))
        selected = (indices >= start) & (indices < stop)
        good = selected & mask & np.isfinite(estimate) & np.isfinite(truth)
        count = int(good.sum())
        output[name] = {
            "expected": max(0, stop - start),
            "valid": count,
            "mae_hz": (
                float(np.mean(np.abs(estimate[good] - truth[good]))) if count else None
            ),
        }
    return output


def compare_objects(
    left: dict[str, Any],
    right: dict[str, Any],
    *,
    regions: dict[str, tuple[int, int]],
    tolerance_hz: float = 0.0,
) -> dict[str, Any]:
    """Separate truth error, engine parity, and definition differences."""
    left_issues, right_issues = validate_extract(left), validate_extract(right)
    kind = (
        "engine_parity"
        if left.get("method_id") == right.get("method_id")
        else "definition_divergence"
    )
    if left_issues or right_issues:
        return {
            "status": "incomplete_extract",
            "comparison_kind": kind,
            "left_issues": left_issues,
            "right_issues": right_issues,
        }
    if float(left["nominal_hz"]) != float(right["nominal_hz"]):
        return {
            "status": "incompatible_nominal",
            "comparison_kind": kind,
            "left_nominal_hz": left["nominal_hz"],
            "right_nominal_hz": right["nominal_hz"],
        }
    if float(left["fs_hz"]) != float(right["fs_hz"]):
        return {"status": "incompatible_sample_rate", "comparison_kind": kind}
    if len(left["time_s"]) != len(right["time_s"]) or not np.array_equal(
        left["time_s"],
        right["time_s"],
    ):
        return {"status": "incompatible_time_grid", "comparison_kind": kind}
    mask_difference = _first_disagreement(left["valid"], right["valid"])
    freq_difference = _first_disagreement(
        left["estimate_hz"],
        right["estimate_hz"],
        tolerance=tolerance_hz,
    )
    return {
        "status": "comparable",
        "comparison_kind": kind,
        "mask_first_disagreement": mask_difference,
        "frequency_first_disagreement": freq_difference,
        "left_error_by_region": _error_by_region(left, regions),
        "right_error_by_region": _error_by_region(right, regions),
        "truth_error_and_parity_are_distinct": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "extract",
        type=Path,
        help="JSON extract with metadata and sample vectors",
    )
    args = parser.parse_args()
    record = json.loads(args.extract.read_text(encoding="utf-8"))
    issues = validate_extract(record)
    report = {
        "case_id": record.get("case_id"),
        "method_id": record.get("method_id"),
        "issues": issues,
        "accepted_for_comparison": not issues,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if not issues else 2


if __name__ == "__main__":
    raise SystemExit(main())
