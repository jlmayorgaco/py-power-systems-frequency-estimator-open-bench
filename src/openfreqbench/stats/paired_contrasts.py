"""Paired contrasts of method RMSE changes across declared windows."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import math
from typing import Any

import numpy as np


def _value(row: Mapping[str, Any]) -> tuple[float | None, str | None]:
    if row.get("status") != "ok":
        return None, "status"
    try:
        rmse = float(row["rmse_hz"])
        coverage = float(row["coverage"])
    except (KeyError, TypeError, ValueError):
        return None, "missing_metric"
    if not math.isfinite(rmse) or rmse < 0 or not math.isfinite(coverage):
        return None, "nonfinite_metric"
    return rmse, None


def _bootstrap_interval(
    values: Sequence[float],
    *,
    seed: int,
    n_resamples: int,
    confidence_level: float,
) -> tuple[float | None, float | None]:
    if len(values) < 2:
        return None, None
    rng = np.random.default_rng(seed)
    samples = np.asarray(values, dtype=float)
    scale = float(np.max(np.abs(samples)))
    if scale == 0:
        return 0.0, 0.0
    draws = rng.integers(0, len(samples), size=(n_resamples, len(samples)))
    means = (samples[draws] / scale).mean(axis=1)
    alpha = 1.0 - confidence_level
    low, high = np.quantile(means, [alpha / 2.0, 1.0 - alpha / 2.0])
    return float(low * scale), float(high * scale)


def paired_window_contrasts(
    rows: Sequence[Mapping[str, Any]],
    planned_seeds: Sequence[int],
    *,
    method_a: str = "EKF_Freq",
    method_b: str = "ZeroCrossing",
    cycle_window: str = "1cycle",
    short_window: str = "100ms",
    coverage_minimum: float = 0.95,
    margin_hz: float = 0.1,
    bootstrap_seed: int = 42,
    n_resamples: int = 10_000,
) -> dict[str, Any]:
    """Estimate ``(A-B)_100ms - (A-B)_1cycle`` with complete seed pairs only.

    Each input row is one method/seed/step-sign/window observation and
    must include `scenario`, `signal_sha256`, `status`, `rmse_hz`, and
    `coverage`. The pooled bootstrap resamples seed clusters so both step signs
    remain together. Three intervals (pooled, negative, positive) receive
    Bonferroni-adjusted confidence levels. Missing/ineligible pairs remain in
    planned/observed/excluded counts and never affect the estimate.
    """
    if not method_a or not method_b or method_a == method_b:
        raise ValueError("Expected two distinct method names")
    if not 0 <= coverage_minimum <= 1 or margin_hz < 0:
        raise ValueError("Coverage minimum and margin must be nonnegative and bounded")
    if not math.isfinite(margin_hz) or not math.isfinite(coverage_minimum):
        raise ValueError("Coverage minimum and margin must be finite")
    if type(n_resamples) is not int or n_resamples < 1:
        raise ValueError("n_resamples must be a positive integer")
    seeds = tuple(planned_seeds)
    if (
        not seeds
        or any(type(seed) is not int or seed < 0 for seed in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("Expected distinct nonnegative planned seeds")
    expected_windows = {cycle_window, short_window}
    if len(expected_windows) != 2:
        raise ValueError("The two comparison windows must be distinct")
    grouped: dict[tuple[int, int, str, str], Mapping[str, Any]] = {}
    for row in rows:
        try:
            seed = int(row["seed"])
            sign = int(row["sign"])
            window = row["window"]
            method = row["method"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "Rows require integer seed/sign, window, and method",
            ) from exc
        if seed not in seeds or sign not in (-1, 1) or window not in expected_windows:
            raise ValueError("Unexpected seed, step sign, or window")
        if method not in (method_a, method_b):
            raise ValueError(f"Unexpected method: {method}")
        key = (seed, sign, window, method)
        if key in grouped:
            raise ValueError(f"Duplicate row for {key}")
        grouped[key] = row

    excluded: Counter[str] = Counter()

    def stratum(sign: int | None) -> dict[str, Any]:
        differences: list[float] = []
        observed = 0
        local_excluded: Counter[str] = Counter()
        for seed in seeds:
            signs = (-1, 1) if sign is None else (sign,)
            per_seed: list[float] = []
            failed = False
            observed_any = False
            for step_sign in signs:
                cells = {
                    (window, method): grouped.get((seed, step_sign, window, method))
                    for window in expected_windows
                    for method in (method_a, method_b)
                }
                observed_any = observed_any or any(
                    row is not None for row in cells.values()
                )
                if not all(cells.values()):
                    local_excluded["missing_pair"] += 1
                    failed = True
                    continue
                records = [row for row in cells.values() if row is not None]
                identities = {
                    (row.get("scenario"), row.get("signal_sha256")) for row in records
                }
                if len(identities) != 1 or any(
                    not scenario or not digest for scenario, digest in identities
                ):
                    local_excluded["identity_mismatch"] += 1
                    failed = True
                    continue
                measurements: dict[tuple[str, str], float] = {}
                for key, row in cells.items():
                    assert row is not None
                    value, reason = _value(row)
                    if reason is not None:
                        local_excluded[reason] += 1
                        failed = True
                        break
                    assert value is not None
                    try:
                        coverage = float(row["coverage"])
                    except (KeyError, TypeError, ValueError):
                        local_excluded["coverage_missing"] += 1
                        failed = True
                        break
                    if coverage < coverage_minimum:
                        local_excluded["coverage"] += 1
                        failed = True
                        break
                    measurements[key] = value
                if not failed:
                    a_change = (
                        measurements[(short_window, method_a)]
                        - measurements[(cycle_window, method_a)]
                    )
                    b_change = (
                        measurements[(short_window, method_b)]
                        - measurements[(cycle_window, method_b)]
                    )
                    per_seed.append(a_change - b_change)
            if observed_any:
                observed += 1
            if not failed and len(per_seed) == len(signs):
                differences.append(float(np.mean(per_seed)))
        if sign is None:
            excluded.update(local_excluded)
        values = differences
        mean = float(np.mean(values)) if values else None
        # Three prespecified intervals: pooled and two sign-specific strata.
        low, high = _bootstrap_interval(
            values,
            seed=bootstrap_seed,
            n_resamples=n_resamples,
            confidence_level=1.0 - 0.05 / 3,
        )
        decision = "insufficient_pairs"
        if low is not None and high is not None:
            if low > margin_hz:
                decision = "contrast_exceeds_positive_margin"
            elif high < -margin_hz:
                decision = "contrast_exceeds_negative_margin"
            else:
                decision = "inconclusive_within_margin"
        return {
            "mean_hz": mean,
            "low_hz": low,
            "high_hz": high,
            "planned": len(seeds),
            "observed": observed,
            "eligible": len(values),
            "excluded": dict(sorted(local_excluded.items())),
            "decision": decision,
            "confidence_level_bonferroni": 1.0 - 0.05 / 3,
        }

    return {
        "contrast": f"({method_a}-{method_b})_{short_window} - ({method_a}-{method_b})_{cycle_window}",
        "margin_hz": float(margin_hz),
        "coverage_minimum": float(coverage_minimum),
        "primary": stratum(None),
        "by_sign": {"-1": stratum(-1), "+1": stratum(1)},
        "excluded_totals": dict(sorted(excluded.items())),
    }
