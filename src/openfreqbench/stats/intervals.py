"""
openfreqbench/stats/intervals.py

Bootstrap confidence intervals for Monte Carlo run-level metrics (OFB-021).

Run-level vs trace-level
─────────────────────────
Bootstrap CIs here are computed over the *run-level* population: one scalar
metric value per Monte Carlo seed.  They quantify how much the benchmark
result would shift if we re-drew the seed lottery.

They do NOT apply within a single waveform trace (intra-trace variation is
captured by the per-trace metric windows in ``compute_metrics()``).

Usage
──────
    from openfreqbench.stats.intervals import bootstrap_ci_mean, bootstrap_ci

    ci = bootstrap_ci_mean(rmse_per_seed, level=95.0)
    # ci.lo, ci.hi, ci.n_valid, ci.n_boot …

    ci_med = bootstrap_ci(rmse_per_seed, statistic="median", level=95.0)
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np

from openfreqbench.stats.models import BootstrapCI

# Default resample count.  500 is fast; use 2000+ for publication figures.
_N_BOOT_DEFAULT = 500


def _finite_1d(x: Any) -> np.ndarray[Any, Any]:
    a = np.asarray(x, dtype=float).reshape(-1)
    return np.asarray(a[np.isfinite(a)])


def bootstrap_ci(
    data: Any,
    statistic: Literal["mean", "median"] = "mean",
    *,
    n_boot: int = _N_BOOT_DEFAULT,
    level: float = 95.0,
    rng_seed: int = 0,
    metric: str = "",
) -> BootstrapCI:
    """Compute a bootstrap CI for ``statistic`` over ``data``.

    Args:
        data:      1-D array-like of run-level scalar values (NaN-filtered).
        statistic: ``"mean"`` or ``"median"``.
        n_boot:    Number of bootstrap resamples.
        level:     Confidence level in percent (e.g. ``95.0``).
        rng_seed:  RNG seed for reproducibility.
        metric:    Optional metric name stored in the result.

    Returns:
        :class:`BootstrapCI` with ``lo``, ``hi``, ``n_valid``, ``n_boot``.
        If fewer than 2 valid samples, ``lo == hi == point_estimate``.
    """
    _VALID = {"mean", "median"}
    if statistic not in _VALID:
        raise ValueError(f"statistic must be one of {_VALID}, got {statistic!r}")
    if level <= 0.0 or level >= 100.0:
        raise ValueError(f"level must be in (0, 100), got {level}")
    if n_boot < 1:
        raise ValueError(f"n_boot must be ≥ 1, got {n_boot}")

    a = _finite_1d(data)
    fn = np.mean if statistic == "mean" else np.median

    if a.size == 0:
        return BootstrapCI(
            metric=metric,
            statistic=statistic,
            lo=float("nan"),
            hi=float("nan"),
            level=level,
            n_valid=0,
            n_boot=n_boot,
        )

    point = float(fn(a))

    if a.size < 2:
        return BootstrapCI(
            metric=metric,
            statistic=statistic,
            lo=point,
            hi=point,
            level=level,
            n_valid=int(a.size),
            n_boot=n_boot,
        )

    rng = np.random.default_rng(rng_seed)
    boot_stats = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        boot_stats[i] = float(fn(rng.choice(a, size=a.size, replace=True)))

    tail = (100.0 - level) / 2.0
    lo = float(np.percentile(boot_stats, tail))
    hi = float(np.percentile(boot_stats, 100.0 - tail))

    return BootstrapCI(
        metric=metric,
        statistic=statistic,
        lo=lo,
        hi=hi,
        level=level,
        n_valid=int(a.size),
        n_boot=n_boot,
    )


def bootstrap_ci_mean(
    data: Any,
    *,
    n_boot: int = _N_BOOT_DEFAULT,
    level: float = 95.0,
    rng_seed: int = 0,
    metric: str = "",
) -> BootstrapCI:
    """Shorthand: bootstrap CI for the mean.  See :func:`bootstrap_ci`."""
    return bootstrap_ci(
        data,
        statistic="mean",
        n_boot=n_boot,
        level=level,
        rng_seed=rng_seed,
        metric=metric,
    )


def bootstrap_ci_median(
    data: Any,
    *,
    n_boot: int = _N_BOOT_DEFAULT,
    level: float = 95.0,
    rng_seed: int = 0,
    metric: str = "",
) -> BootstrapCI:
    """Shorthand: bootstrap CI for the median.  See :func:`bootstrap_ci`."""
    return bootstrap_ci(
        data,
        statistic="median",
        n_boot=n_boot,
        level=level,
        rng_seed=rng_seed,
        metric=metric,
    )


def bootstrap_ci_all_metrics(
    runs: list[dict[str, Any]],
    metrics: list[str] | None = None,
    *,
    statistic: Literal["mean", "median"] = "mean",
    n_boot: int = _N_BOOT_DEFAULT,
    level: float = 95.0,
    rng_seed: int = 0,
) -> dict[str, BootstrapCI]:
    """Compute bootstrap CIs for all (or selected) metrics across MC runs.

    Args:
        runs:     List of per-seed metric dicts (from :func:`aggregate_monte_carlo`
                  input, *not* the aggregated output).
        metrics:  Metric keys to process.  ``None`` → all keys in ``runs[0]``.
        statistic, n_boot, level, rng_seed: passed to :func:`bootstrap_ci`.

    Returns:
        Dict mapping metric name → :class:`BootstrapCI`.
    """
    if not runs:
        return {}

    keys = metrics if metrics is not None else list(runs[0].keys())
    result: dict[str, BootstrapCI] = {}

    for k in keys:
        vals: list[float] = []
        for r in runs:
            entry = r.get(k)
            if entry is None:
                continue
            v = entry.get("value") if isinstance(entry, dict) else entry
            if v is not None and isinstance(v, int | float) and math.isfinite(float(v)):
                vals.append(float(v))
        result[k] = bootstrap_ci(
            vals,
            statistic=statistic,
            n_boot=n_boot,
            level=level,
            rng_seed=rng_seed,
            metric=k,
        )

    return result
