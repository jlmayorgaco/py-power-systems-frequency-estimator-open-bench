"""
openfreqbench/stats/aggregate.py

Monte Carlo aggregation: N run-level metric dicts -> full statistical summary.

Run-level vs trace-level uncertainty
──────────────────────────────────────
All statistics here operate on the **run-level** population: one scalar metric
value per Monte Carlo seed.  This is distinct from intra-trace variation
(e.g. sample-by-sample RMSE windows), which is captured inside
``compute_metrics()``.  The bootstrap CIs (``ci95_lo``, ``ci95_hi``) quantify
how much the benchmark result shifts across the seed lottery — they have no
meaning when applied to within-trace sample arrays.

Computes per-metric:
  n, n_valid, n_nan
  mean, std, median, min, max
  p1, p5, p25, p50, p75, p95, p99
  cov   -- coefficient of variation (std / |mean|), dimensionless
  ci95_lo, ci95_hi -- bootstrap 95% CI on mean (via stats/intervals.py)

Also provides:
  compare_estimators()  -- Welch t-test between two metric distributions
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import numpy as np

from openfreqbench.stats.intervals import bootstrap_ci_mean

if TYPE_CHECKING:
    pass


_N_BOOTSTRAP = 500
_PERCENTILES = (1, 5, 25, 50, 75, 95, 99)


def _stat_block(a: np.ndarray[Any, Any], n_total: int) -> dict[str, Any]:
    """Compute the full statistical block for a 1-D array of finite values."""
    n_valid = int(a.size)
    n_nan = n_total - n_valid

    if n_valid == 0:
        nan = float("nan")
        base = {
            k: nan
            for k in (
                "mean",
                "std",
                "median",
                "min",
                "max",
                "cov",
                "ci95_lo",
                "ci95_hi",
                *(f"p{p}" for p in _PERCENTILES),
            )
        }
        base.update({"n": n_total, "n_valid": 0, "n_nan": n_nan})
        return base

    mean = float(np.mean(a))
    std = float(np.std(a, ddof=min(1, n_valid - 1)))
    median = float(np.median(a))
    mn = float(np.min(a))
    mx = float(np.max(a))
    cov = (std / abs(mean)) if abs(mean) > 1e-300 else float("nan")
    ci = bootstrap_ci_mean(a, n_boot=_N_BOOTSTRAP)
    ci_lo, ci_hi = ci.lo, ci.hi

    pct_vals = {f"p{p}": float(np.percentile(a, p)) for p in _PERCENTILES}

    return {
        "n": n_total,
        "n_valid": n_valid,
        "n_nan": n_nan,
        "mean": mean,
        "std": std,
        "median": median,
        "min": mn,
        "max": mx,
        "cov": cov,
        "ci95_lo": ci_lo,
        "ci95_hi": ci_hi,
        **pct_vals,
    }


_STATS_PROVENANCE_VERSION = "1.0.0"


def aggregate_monte_carlo(
    runs: list[dict[str, Any]],
    cfg: Any | None = None,  # Optional[MetricConfig] — lazy to avoid circular
    *,
    seeds: list[int] | None = None,
    n_runs_attempted: int | None = None,
) -> dict[str, dict[str, Any]]:
    """
    Aggregate N run-level metric dicts into a full statistical summary.

    Each element of `runs` is a metric dict keyed by metric name,
    where each value is either a dict with a "value" key, or a plain scalar.

    Args:
        runs:               Per-seed metric dicts (one per completed run).
        cfg:                Optional MetricConfig for metadata injection.
        seeds:              Explicit seed list used to produce ``runs``
                            (OFB-030 provenance).  Pass via
                            :class:`~openfreqbench.core.seed_schedule.SeedSchedule`.
        n_runs_attempted:   Number of runs attempted (may exceed ``len(runs)``
                            if some failed).  Defaults to ``len(runs)``.

    Returns: {metric_name: stat_block} where stat_block has keys:
        n, n_valid, n_nan, mean, std, median, min, max,
        cov, ci95_lo, ci95_hi,
        p1, p5, p25, p50, p75, p95, p99

    A special ``_provenance`` key is always included with provenance metadata.
    """
    if not runs:
        return {}

    keys = list(runs[0].keys())
    n_total = len(runs)
    agg: dict[str, dict[str, Any]] = {}

    for k in keys:
        raw_vals: list[float] = []
        for r in runs:
            entry = r.get(k)
            if entry is None:
                continue
            v = entry.get("value") if isinstance(entry, dict) else entry
            if v is not None and isinstance(v, int | float) and math.isfinite(float(v)):
                raw_vals.append(float(v))

        a = np.asarray(raw_vals, dtype=float)
        agg[k] = _stat_block(a, n_total)

    if cfg is not None:
        for key, val in [("_meta_fs_hz", cfg.fs_hz), ("_meta_f_nom", cfg.f_nom)]:
            agg[key] = _stat_block(np.array([float(val)]), 1)

    # OFB-030: provenance block
    attempted = n_runs_attempted if n_runs_attempted is not None else n_total
    n_failed = max(0, attempted - n_total)
    seed_hash: str | None = None
    if seeds is not None:
        import hashlib
        import json as _json

        seed_hash = hashlib.sha256(_json.dumps(seeds).encode()).hexdigest()[:16]
    agg["_provenance"] = {
        "n_runs_attempted": attempted,
        "n_runs_completed": n_total,
        "n_runs_failed": n_failed,
        "seeds": seeds,
        "seed_hash": seed_hash,
        "stats_version": _STATS_PROVENANCE_VERSION,
    }
    dynamic_rules = []
    for run in runs:
        dyn_rmse = run.get("DYN_RMSE_HZ")
        dyn_meta = dyn_rmse.get("meta") if isinstance(dyn_rmse, dict) else None
        rule = dyn_meta.get("window_rule") if isinstance(dyn_meta, dict) else None
        if isinstance(rule, str):
            dynamic_rules.append(rule)
    if len(dynamic_rules) == n_total and len(set(dynamic_rules)) == 1:
        agg["_provenance"]["dynamic_window_rule"] = dynamic_rules[0]

    return agg


# ─────────────────────────────────────────────────────────────────────────────
# Paired comparison utilities
# ─────────────────────────────────────────────────────────────────────────────


def compare_estimators(
    runs_a: list[dict[str, Any]],
    runs_b: list[dict[str, Any]],
    metric: str = "RMSE_HZ",
) -> dict[str, Any]:
    """
    Welch's t-test comparison of metric distributions for two estimators.

    Returns a dict with:
        mean_a, mean_b, delta_mean (a - b),
        t_stat, p_value, significant (p < 0.05),
        n_a, n_b
    """
    try:
        from scipy.stats import ttest_ind
    except ImportError:
        return {"error": "scipy not available for statistical comparison"}

    def _extract(runs: list[dict[str, Any]]) -> np.ndarray[Any, Any]:
        vals = []
        for r in runs:
            entry = r.get(metric)
            v = entry.get("value") if isinstance(entry, dict) else entry
            if v is not None and isinstance(v, int | float) and math.isfinite(float(v)):
                vals.append(float(v))
        return np.asarray(vals, dtype=float)

    a = _extract(runs_a)
    b = _extract(runs_b)

    if a.size < 2 or b.size < 2:
        return {"error": "insufficient data", "n_a": int(a.size), "n_b": int(b.size)}

    t_stat, p_val = ttest_ind(a, b, equal_var=False)
    return {
        "metric": metric,
        "mean_a": float(np.mean(a)),
        "mean_b": float(np.mean(b)),
        "delta_mean": float(np.mean(a) - np.mean(b)),
        "t_stat": float(t_stat),
        "p_value": float(p_val),
        "significant": bool(p_val < 0.05),
        "n_a": int(a.size),
        "n_b": int(b.size),
    }
