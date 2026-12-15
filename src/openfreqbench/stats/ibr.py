"""Paired event-window statistics for saved IBR trials."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import re
from typing import Any

import numpy as np

KEYS = ("1cy", "100ms", "150-500ms")
ZC, EKF = "ZeroCrossing", "EKF_Freq"
METHODS = (ZC, EKF)


def window_keys(extra: Iterable[str] = ()) -> tuple[str, ...]:
    """Include event-relative windows expressed as an integer duration in milliseconds."""
    keys = set(extra)
    invalid = {
        k for k in keys if k not in KEYS and not re.fullmatch(r"[1-9][0-9]*ms", k)
    }
    if invalid:
        raise ValueError(f"Unknown window keys: {sorted(invalid)}")
    central = sorted(keys - set(KEYS), key=lambda k: int(k[:-2]))
    first_100 = (KEYS[1],) if not central or KEYS[1] in keys else ()
    return (KEYS[0], *central, *first_100, KEYS[2])


def _quantiles(values: list[float]) -> list[float] | None:
    return np.quantile(values, [0.05, 0.5, 0.95]).tolist() if values else None


def summarize(
    rows: Iterable[dict[str, Any]],
    seeds: Sequence[int],
) -> dict[str, dict[str, Any]]:
    """Summarize per-method scores and within-seed EKF minus zero-crossing differences."""
    allowed = set(seeds)
    if not seeds or len(allowed) != len(seeds):
        raise ValueError("Expected distinct trial seeds")
    cells: dict[tuple[int, str, str], float | None] = {}
    signals: dict[int, str] = {}
    keys = set()
    for row in rows:
        seed, key, method = int(row["seed"]), str(row["key"]), str(row["method"])
        if seed not in allowed or method not in METHODS:
            raise ValueError("Unknown trial or method")
        keys.add(key)
        if signals.setdefault(seed, row["signal_sha256"]) != row["signal_sha256"]:
            raise ValueError("Mismatched signal")
        index = (seed, key, method)
        if index in cells:
            raise ValueError("Duplicate score")
        cells[index] = None
        if row["status"] == "ok":
            error = float(row["rmse_hz"])
            if not np.isfinite(error) or error < 0:
                raise ValueError("Invalid RMSE")
            cells[index] = error

    result = {}
    for key in window_keys(keys):
        differences = []
        method_values: dict[str, list[float]] = {method: [] for method in METHODS}
        for seed in seeds:
            x, y = (cells.get((seed, key, method)) for method in METHODS)
            for method, value in zip(METHODS, (x, y), strict=True):
                if value is not None:
                    method_values[method].append(value)
            if x is not None and y is not None:
                differences.append(y - x)
        result[key] = {
            "pairs": len(differences),
            "planned": len(seeds),
            "p05_median_p95_hz": _quantiles(differences),
            "methods": {
                method: {"valid": len(values), "p05_median_p95_hz": _quantiles(values)}
                for method, values in method_values.items()
            },
        }
    return result


def window_label(key: str) -> str:
    """Return an unambiguous display label for a saved event-relative window."""
    if key == "1cy":
        return "First cycle"
    if key == "100ms":
        return "First 100 ms"
    if key == "150-500ms":
        return "150-500 ms"
    return f"First {int(key[:-2])} ms"
