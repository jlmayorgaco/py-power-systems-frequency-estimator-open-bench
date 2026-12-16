"""
openfreqbench/stats/effect_sizes.py

Effect size metrics for estimator comparisons (OFB-023).

Why effect sizes matter
────────────────────────
A hypothesis test answers "is there a difference?"; effect size answers
"how large is the difference?"  For engineering conclusions, practical
significance (effect size) matters as much as statistical significance.

Measures provided
──────────────────
  ``cohens_d``          — Parametric.  Standardised mean difference.
                          Interpretation thresholds (|d|):
                            < 0.2  negligible
                            0.2-0.5  small
                            0.5-0.8  medium
                            ≥ 0.8  large

  ``rank_biserial_r``   — Nonparametric complement (range -1..+1).
                          Equivalent to 2·(U / n_a·n_b) - 1 where U is the
                          Mann-Whitney U statistic.
                          Interpretation mirrors |r|: 0.1 small, 0.3 medium, 0.5 large.

Use ``compute_effect_sizes`` to obtain both in a single :class:`EffectSizeResult`.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from openfreqbench.stats.models import EffectSizeResult


def _finite_1d(x: Any) -> np.ndarray[Any, Any]:
    a = np.asarray(x, dtype=float).reshape(-1)
    return np.asarray(a[np.isfinite(a)])


def _interpret_d(abs_d: float) -> str:
    if not np.isfinite(abs_d):
        return "unknown"
    if abs_d < 0.2:
        return "negligible"
    if abs_d < 0.5:
        return "small"
    if abs_d < 0.8:
        return "medium"
    return "large"


def cohens_d(a: Any, b: Any) -> float:
    """Compute Cohen's d (pooled standard deviation).

    Positive value means group A has a larger mean than group B.

    Returns:
        Cohen's d as a float.  ``nan`` if fewer than 2 samples in either group.
    """
    fa, fb = _finite_1d(a), _finite_1d(b)
    if fa.size < 2 or fb.size < 2:
        return float("nan")
    mean_diff = float(np.mean(fa)) - float(np.mean(fb))
    # Pooled standard deviation (Hedges' correction uses n-1)
    var_a = float(np.var(fa, ddof=1))
    var_b = float(np.var(fb, ddof=1))
    pooled_std = float(
        np.sqrt(
            ((fa.size - 1) * var_a + (fb.size - 1) * var_b) / (fa.size + fb.size - 2),
        ),
    )
    if pooled_std < 1e-300:
        return float("nan")
    return mean_diff / pooled_std


def rank_biserial_r(a: Any, b: Any) -> float:
    """Compute the rank-biserial correlation (nonparametric effect size).

    Derived from the Mann-Whitney U statistic:
        r = 1 - 2·U / (n_a · n_b)
    where U counts how often a member of group B exceeds one from group A.

    Positive value means group A tends to have larger values than group B
    (same sign convention as Cohen's d).

    Returns:
        Rank-biserial r in [-1, +1].  ``nan`` if either group is empty.
    """
    fa, fb = _finite_1d(a), _finite_1d(b)
    if fa.size == 0 or fb.size == 0:
        return float("nan")

    # Count ties-corrected Mann-Whitney U for group B over group A
    # (number of (a, b) pairs where b > a)
    u_b = float(np.sum(fa[:, None] < fb[None, :]))
    u_b += 0.5 * float(np.sum(fa[:, None] == fb[None, :]))  # half-credit for ties
    n_pairs = float(fa.size * fb.size)
    # r = (U_a - U_b) / n_pairs  where U_a + U_b = n_pairs
    u_a = n_pairs - u_b
    return float((u_a - u_b) / n_pairs)


def compute_effect_sizes(
    a: Any,
    b: Any,
    metric: str = "",
) -> EffectSizeResult:
    """Compute Cohen's d and rank-biserial r for groups A and B.

    Args:
        a, b:   Per-seed metric values for two estimators (1-D array-like).
        metric: Metric name (stored in result).

    Returns:
        :class:`EffectSizeResult` with both effect sizes and a verbal
        interpretation based on |Cohen's d|.
    """
    fa, fb = _finite_1d(a), _finite_1d(b)
    d = cohens_d(fa, fb)
    r = rank_biserial_r(fa, fb)
    interp = _interpret_d(abs(d) if np.isfinite(d) else float("nan"))
    return EffectSizeResult(
        metric=metric,
        cohens_d=d,
        rank_biserial_r=r,
        n_a=int(fa.size),
        n_b=int(fb.size),
        interpretation=interp,
    )
