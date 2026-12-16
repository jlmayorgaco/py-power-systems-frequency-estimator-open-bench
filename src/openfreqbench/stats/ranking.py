"""
openfreqbench/stats/ranking.py

Estimator ranking and rank-stability analysis (OFB-024).

Rank stability matters because a benchmark that produces different winner
rankings across scenarios is not trustworthy — it means the "best" estimator
is scenario-dependent.

Metrics produced
─────────────────
  ``rank_estimators``      — Given a metric matrix (estimators * scenarios),
                             return mean ranks, sorted list, and summary stats.

  ``kendalls_w``           — Kendall's coefficient of concordance W ∈ [0, 1].
                             W ≈ 1: all scenarios agree on ranking.
                             W ≈ 0: scenario rankings are inconsistent.

  ``mean_pairwise_spearman`` — Average pairwise Spearman rho across scenarios.

  ``rank_stability``       — Returns a full :class:`RankingResult` combining
                             the above.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np

from openfreqbench.stats.models import RankingResult


def _rank_column(col: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """Return ranks (1 = smallest) for a 1-D column, NaN → excluded."""
    finite_mask = np.isfinite(col)
    ranks = np.full(col.size, np.nan)
    if np.sum(finite_mask) == 0:
        return ranks
    order = np.argsort(col[finite_mask])
    r = np.empty(np.sum(finite_mask), dtype=float)
    r[order] = np.arange(1, np.sum(finite_mask) + 1, dtype=float)
    ranks[finite_mask] = r
    return ranks


def _spearman_rho(x: np.ndarray[Any, Any], y: np.ndarray[Any, Any]) -> float:
    """Spearman rho between two rank vectors (NaN-safe via paired exclusion)."""
    mask = np.isfinite(x) & np.isfinite(y)
    xm, ym = x[mask], y[mask]
    n = int(xm.size)
    if n < 3:
        return float("nan")
    rx = _rank_column(xm)
    ry = _rank_column(ym)
    d2 = np.sum((rx - ry) ** 2)
    rho = 1.0 - 6.0 * d2 / (n * (n**2 - 1))
    return float(rho)


def kendalls_w(rank_matrix: np.ndarray[Any, Any]) -> float:
    """Compute Kendall's W (coefficient of concordance).

    Args:
        rank_matrix: 2-D array of shape ``(n_estimators, n_scenarios)``.
                     Each column is a ranking (1-based) for one scenario.
                     NaN columns are skipped.

    Returns:
        W ∈ [0, 1].  ``nan`` if fewer than 2 valid scenarios or 2 estimators.
    """
    mat = np.asarray(rank_matrix, dtype=float)
    if mat.ndim != 2:
        return float("nan")
    n_est, n_scen = mat.shape

    # Keep only columns with at least one finite value
    valid_cols = [j for j in range(n_scen) if np.any(np.isfinite(mat[:, j]))]
    if len(valid_cols) < 2 or n_est < 2:
        return float("nan")

    m = mat[:, valid_cols]  # shape (n_est, k_valid)
    k = m.shape[1]

    # Re-rank each column to handle partial NaN
    for j in range(k):
        m[:, j] = _rank_column(m[:, j])

    # Rank sums per estimator (sum across scenarios)
    row_sums = np.nansum(m, axis=1)
    s = np.nansum((row_sums - np.nanmean(row_sums)) ** 2)
    denom = (k**2 * (n_est**3 - n_est)) / 12.0
    if denom < 1e-300:
        return float("nan")
    return float(min(s / denom, 1.0))


def mean_pairwise_spearman(rank_matrix: np.ndarray[Any, Any]) -> float:
    """Mean pairwise Spearman rho across all scenario pairs.

    Args:
        rank_matrix: Shape ``(n_estimators, n_scenarios)``.

    Returns:
        Mean rho over all C(n_scenarios, 2) pairs.  ``nan`` if < 2 scenarios.
    """
    mat = np.asarray(rank_matrix, dtype=float)
    if mat.ndim != 2 or mat.shape[1] < 2:
        return float("nan")

    n_scen = mat.shape[1]
    rhos = []
    for j1, j2 in combinations(range(n_scen), 2):
        rho = _spearman_rho(mat[:, j1], mat[:, j2])
        if np.isfinite(rho):
            rhos.append(rho)

    return float(np.mean(rhos)) if rhos else float("nan")


def rank_estimators(
    scores: dict[str, dict[str, float]],
    lower_is_better: bool = True,
) -> dict[str, float]:
    """Compute mean rank for each estimator across scenarios.

    Args:
        scores: Nested dict ``{estimator: {scenario: metric_value}}``.
        lower_is_better: If True, lower metric = better rank (e.g. RMSE).

    Returns:
        Dict mapping estimator name → mean rank (1 = best).
    """
    estimators = list(scores.keys())
    scenarios = sorted({s for v in scores.values() for s in v})
    if not estimators or not scenarios:
        return {}

    mat = np.full((len(estimators), len(scenarios)), np.nan)
    for i, est in enumerate(estimators):
        for j, scen in enumerate(scenarios):
            v = scores[est].get(scen)
            if v is not None and np.isfinite(float(v)):
                mat[i, j] = float(v)

    if not lower_is_better:
        mat = -mat  # flip so "rank 1 = highest value"

    # Rank within each scenario column
    rank_mat = np.full_like(mat, np.nan)
    for j in range(len(scenarios)):
        rank_mat[:, j] = _rank_column(mat[:, j])

    mean_ranks = np.nanmean(rank_mat, axis=1)
    return {est: float(r) for est, r in zip(estimators, mean_ranks)}


def rank_stability(
    scores: dict[str, dict[str, float]],
    lower_is_better: bool = True,
) -> RankingResult:
    """Full ranking stability analysis.

    Args:
        scores: ``{estimator: {scenario: metric_value}}``.
        lower_is_better: If True, lower metric = better rank.

    Returns:
        :class:`RankingResult` with mean ranks, Kendall's W, mean Spearman,
        and an ordered list of estimators (rank 1 first).
    """
    estimators = list(scores.keys())
    scenarios = sorted({s for v in scores.values() for s in v})

    if not estimators or not scenarios:
        return RankingResult(
            estimators=[],
            ranks={},
            kendalls_w=float("nan"),
            mean_spearman=float("nan"),
            n_scenarios=0,
        )

    mat = np.full((len(estimators), len(scenarios)), np.nan)
    for i, est in enumerate(estimators):
        for j, scen in enumerate(scenarios):
            v = scores[est].get(scen)
            if v is not None and np.isfinite(float(v)):
                mat[i, j] = float(v)

    if not lower_is_better:
        mat = -mat

    # Rank within each scenario column
    rank_mat = np.full_like(mat, np.nan)
    for j in range(len(scenarios)):
        rank_mat[:, j] = _rank_column(mat[:, j])

    mean_ranks = {
        est: float(r) for est, r in zip(estimators, np.nanmean(rank_mat, axis=1))
    }
    ordered = sorted(mean_ranks, key=lambda e: mean_ranks[e])

    w = kendalls_w(rank_mat)
    rho = mean_pairwise_spearman(rank_mat)

    return RankingResult(
        estimators=ordered,
        ranks=mean_ranks,
        kendalls_w=w,
        mean_spearman=rho,
        n_scenarios=len(scenarios),
    )
