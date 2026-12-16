"""Compare measured run summaries against a user-supplied TTE reference."""

from __future__ import annotations

import math
from typing import Any


def _mean_wall_ms(summary: dict[str, Any], label: str) -> dict[str, float]:
    if summary.get("schema") != "ofb-tte-v1":
        raise ValueError(f"{label} summary must use schema ofb-tte-v1")
    if summary.get("unit") != "one method on one full realization":
        raise ValueError(f"{label} summary has unsupported TTE unit")
    methods = summary.get("methods")
    if not isinstance(methods, dict) or not methods:
        raise ValueError(f"{label} summary must contain methods")
    result: dict[str, float] = {}
    for name, record in methods.items():
        if not isinstance(name, str) or not isinstance(record, dict):
            raise ValueError(f"{label} method records must be named objects")
        wall = record.get("wall_ms")
        if not isinstance(wall, dict) or wall.get("status") != "measured":
            raise ValueError(f"{label} method {name!r} has no measured wall_ms")
        mean = wall.get("mean")
        if (
            not isinstance(mean, int | float)
            or isinstance(mean, bool)
            or not math.isfinite(mean)
            or mean <= 0
        ):
            raise ValueError(f"{label} method {name!r} has invalid measured mean")
        result[name] = float(mean)
    return result


def compare_tte_summaries(
    baseline: dict[str, Any],
    current: dict[str, Any],
    *,
    threshold_fraction: float = 0.10,
) -> dict[str, Any]:
    """Report per-method measured mean wall-TTE changes and threshold status."""
    if (
        not math.isfinite(threshold_fraction)
        or threshold_fraction < 0
        or threshold_fraction > 10
    ):
        raise ValueError("threshold_fraction must be finite and between 0 and 10")
    base = _mean_wall_ms(baseline, "baseline")
    candidate = _mean_wall_ms(current, "current")
    if set(base) != set(candidate):
        raise ValueError(
            f"baseline/current method sets differ: "
            f"baseline-only={sorted(set(base) - set(candidate))}, "
            f"current-only={sorted(set(candidate) - set(base))}",
        )
    methods: dict[str, dict[str, float | bool]] = {}
    for name in sorted(base):
        change = candidate[name] / base[name] - 1.0
        methods[name] = {
            "baseline_mean_wall_ms": base[name],
            "current_mean_wall_ms": candidate[name],
            "regression_fraction": change,
            "regression_percent": change * 100,
            "exceeds_threshold": change > threshold_fraction + 1e-12,
        }
    failed = [name for name, row in methods.items() if row["exceeds_threshold"]]
    return {
        "schema": "ofb-tte-regression-v1",
        "source": "measured",
        "threshold_fraction": threshold_fraction,
        "passed": not failed,
        "failed_methods": failed,
        "methods": methods,
    }
