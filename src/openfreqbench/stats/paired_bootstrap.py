"""Percentile bootstrap of paired run-level RMSE differences."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import math
from typing import Any

import numpy as np

_METHODS = ("EKF_Freq", "ZeroCrossing")
_MAX_DRAWS = 1_000_000


def _interval(
    differences: list[float],
    seed: int,
    n_resamples: int,
    confidence: float = 0.95,
) -> tuple[float, float]:
    """Compute a percentile interval with bounded draw matrices."""
    rng = np.random.default_rng(seed)
    values = np.asarray(differences, dtype=float)
    scale = float(np.max(np.abs(values)))
    if scale == 0:
        return 0.0, 0.0
    values = values / scale
    n = values.size
    means = np.empty(n_resamples, dtype=float)
    batch = max(1, _MAX_DRAWS // n)
    for start in range(0, n_resamples, batch):
        count = min(batch, n_resamples - start)
        if n <= _MAX_DRAWS:
            indices = rng.integers(n, size=(count, n))
            means[start : start + count] = (values[indices] / n).sum(axis=1)
        else:
            total = 0.0
            for offset in range(0, n, _MAX_DRAWS):
                size = min(_MAX_DRAWS, n - offset)
                total += float((values[rng.integers(n, size=size)] / n).sum())
            means[start] = total
    tail = 2.5 if confidence == 0.95 else (1 - confidence) * 50
    low, high = np.percentile(means, [tail, 100 - tail])
    return float(np.clip(low, -1, 1) * scale), float(np.clip(high, -1, 1) * scale)


def _row_seed(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, str | int):
        raise ValueError("Row seed must be an integer")
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError("Row seed must be an integer") from exc
    if parsed < 0:
        raise ValueError("Row seed must be nonnegative")
    return parsed


def _difference(
    a: Mapping[str, Any],
    b: Mapping[str, Any],
) -> tuple[float | None, str | None]:
    for field in ("scenario", "signal_sha256"):
        if a.get(field) != b.get(field):
            return None, "identity_mismatch"
    if a.get("status") != "ok" or b.get("status") != "ok":
        return None, "status"
    try:
        x, y = float(a["rmse_hz"]), float(b["rmse_hz"])
    except (KeyError, TypeError, ValueError):
        return None, "nonfinite_rmse"
    if not math.isfinite(x) or not math.isfinite(y) or x < 0 or y < 0:
        return None, "nonfinite_rmse"
    return x - y, None


def bootstrap_rows(
    rows: Sequence[Mapping[str, Any]],
    seeds: Sequence[int],
    *,
    seed: int = 42,
    n_resamples: int = 2000,
    methods: tuple[str, str] = _METHODS,
    confidence: float = 0.95,
) -> dict[str, dict[str, Any]]:
    """Bootstrap the first method minus the second, paired by seed and window.

    Observed counts seeds with both rows, regardless of validity. Eligible
    counts pairs with matching provenance, status ok and finite nonnegative
    RMSE. The percentile interval (95% by default) requires at least two eligible seeds.
    Missing windows cannot be inferred from an empty input, so it returns {}.
    """
    if len(methods) != 2 or len(set(methods)) != 2 or not all(methods):
        raise ValueError("Expected two distinct method identifiers")
    planned = tuple(seeds)
    if any(type(s) is not int or s < 0 for s in planned) or len(set(planned)) != len(
        planned,
    ):
        raise ValueError("Expected distinct nonnegative integer seeds")
    if type(seed) is not int or seed < 0:
        raise ValueError("Bootstrap seed must be a nonnegative integer")
    if type(n_resamples) is not int or n_resamples < 1:
        raise ValueError("n_resamples must be a positive integer")
    if not math.isfinite(confidence) or not 0 < confidence < 1:
        raise ValueError("Confidence must be between zero and one")
    expected = set(planned)
    windows: dict[str, dict[int, dict[str, Mapping[str, Any]]]] = {}
    for row in rows:
        try:
            s = _row_seed(row["seed"])
            key, method = row["key"], row["method"]
        except KeyError as exc:
            raise ValueError(f"Missing CSV field {exc.args[0]}") from exc
        if s not in expected:
            raise ValueError(f"Unexpected seed {s}")
        if not isinstance(key, str) or not key or method not in methods:
            raise ValueError("Expected a window key and a supported method")
        pair = windows.setdefault(key, {}).setdefault(s, {})
        if method in pair:
            raise ValueError(f"Duplicate row for {key}, seed {s}, method {method}")
        pair[method] = row

    output: dict[str, dict[str, Any]] = {}
    for key in sorted(windows):
        pairs = windows[key]
        differences = []
        excluded: Counter[str] = Counter()
        observed = 0
        for s in sorted(planned):
            pair = pairs.get(s, {})
            if not all(method in pair for method in methods):
                excluded["missing_pair"] += 1
                continue
            observed += 1
            delta, reason = _difference(pair[methods[0]], pair[methods[1]])
            if reason is not None:
                excluded[reason] += 1
            else:
                assert delta is not None
                differences.append(delta)
        low, high = (
            _interval(differences, seed, n_resamples, confidence)
            if len(differences) >= 2
            else (None, None)
        )
        scale = max(map(abs, differences), default=0.0)
        mean = (
            (math.fsum(d / scale for d in differences) / len(differences)) * scale
            if scale
            else (0.0 if differences else None)
        )
        output[key] = {
            "mean_hz": mean,
            "low_hz": low,
            "high_hz": high,
            "planned": len(planned),
            "observed": observed,
            "eligible": len(differences),
            "excluded": dict(sorted(excluded.items())),
        }
    return output
