"""
openfreqbench/stats/hypothesis.py

Hypothesis tests for benchmark comparisons (OFB-022, OFB-025).

Two test families
──────────────────
  * **Paired nonparametric** — Wilcoxon signed-rank test (``wilcoxon_test``).
    Use when comparing the *same* seed population across two estimators.
  * **Multi-estimator omnibus** — Kruskal-Wallis H-test (``kruskal_test``).
    Use when comparing 3+ estimators simultaneously; a significant result says
    *at least one* estimator differs without specifying which.

Multiple-comparison correction (OFB-025)
─────────────────────────────────────────
  ``correct_pvalues(p_values, method)`` supports:
    * ``"bonferroni"``  — conservative; FWER control.
    * ``"holm"``        — Holm-Bonferroni step-down; less conservative than Bonferroni.
    * ``"bh"``          — Benjamini-Hochberg; FDR control (recommended for ≥ 10 tests).

  Use corrected p-values in all pairwise tables before drawing conclusions.

Scipy dependency
─────────────────
All test functions require ``scipy``.  They return ``HypothesisResult`` with
``p_value=nan`` and a warning in ``meta`` if scipy is unavailable.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from openfreqbench.stats.models import HypothesisResult


def _finite_1d(x: Any) -> np.ndarray[Any, Any]:
    a = np.asarray(x, dtype=float).reshape(-1)
    return np.asarray(a[np.isfinite(a)])


def _scipy_unavailable(test: str, metric: str, *ns: int) -> HypothesisResult:
    return HypothesisResult(
        test=test,
        metric=metric,
        statistic=float("nan"),
        p_value=float("nan"),
        alpha=0.05,
        significant=False,
        n_samples=tuple(ns),
        meta={"error": "scipy not available"},
    )


# ── Wilcoxon signed-rank test (paired) ───────────────────────────────────────


def wilcoxon_test(
    a: Any,
    b: Any,
    *,
    metric: str = "",
    alternative: str = "two-sided",
    alpha: float = 0.05,
) -> HypothesisResult:
    """Wilcoxon signed-rank test between two paired run-level distributions.

    Args:
        a, b:        1-D array-like of per-seed metric values for two estimators.
                     Must have the same length (one value per shared seed).
        metric:      Name of the metric being tested (stored in result).
        alternative: ``"two-sided"``, ``"greater"``, or ``"less"``.
        alpha:       Significance threshold for the ``significant`` flag.

    Returns:
        :class:`HypothesisResult` with ``test="wilcoxon"``.
    """
    try:
        from scipy.stats import wilcoxon as _wilcoxon
    except ImportError:
        return _scipy_unavailable(
            "wilcoxon",
            metric,
            len(np.asarray(a)),
            len(np.asarray(b)),
        )

    fa, fb = _finite_1d(a), _finite_1d(b)
    n = min(fa.size, fb.size)
    fa, fb = fa[:n], fb[:n]

    if n < 5:
        return HypothesisResult(
            test="wilcoxon",
            metric=metric,
            statistic=float("nan"),
            p_value=float("nan"),
            alpha=alpha,
            significant=False,
            n_samples=(int(n), int(n)),
            meta={"error": "insufficient paired samples (< 5)"},
        )

    diff = fa - fb
    if np.all(diff == 0.0):
        return HypothesisResult(
            test="wilcoxon",
            metric=metric,
            statistic=0.0,
            p_value=1.0,
            alpha=alpha,
            significant=False,
            n_samples=(int(n), int(n)),
            meta={"note": "all differences zero"},
        )

    stat, pval = _wilcoxon(fa, fb, alternative=alternative)
    return HypothesisResult(
        test="wilcoxon",
        metric=metric,
        statistic=float(stat),
        p_value=float(pval),
        alpha=alpha,
        significant=bool(float(pval) < alpha),
        n_samples=(int(n), int(n)),
        meta={"alternative": alternative},
    )


# ── Kruskal-Wallis omnibus test ───────────────────────────────────────────────


def kruskal_test(
    *groups: Any,
    metric: str = "",
    alpha: float = 0.05,
) -> HypothesisResult:
    """Kruskal-Wallis H-test for differences across 3+ estimator distributions.

    Args:
        *groups: Two or more 1-D array-like objects (one per estimator).
        metric:  Name of the metric being tested.
        alpha:   Significance threshold.

    Returns:
        :class:`HypothesisResult` with ``test="kruskal"``.
        A significant result (small p) indicates *at least one* group differs.
    """
    try:
        from scipy.stats import kruskal as _kruskal
    except ImportError:
        return _scipy_unavailable(
            "kruskal",
            metric,
            *(len(np.asarray(g)) for g in groups),
        )

    clean = [_finite_1d(g) for g in groups]
    ns = tuple(int(g.size) for g in clean)
    valid = [g for g in clean if g.size >= 1]

    if len(valid) < 2:
        return HypothesisResult(
            test="kruskal",
            metric=metric,
            statistic=float("nan"),
            p_value=float("nan"),
            alpha=alpha,
            significant=False,
            n_samples=ns,
            meta={"error": "fewer than 2 groups have data"},
        )

    stat, pval = _kruskal(*valid)
    return HypothesisResult(
        test="kruskal",
        metric=metric,
        statistic=float(stat),
        p_value=float(pval),
        alpha=alpha,
        significant=bool(float(pval) < alpha),
        n_samples=ns,
    )


# ── Multiple-comparison correction (OFB-025) ─────────────────────────────────


def correct_pvalues(
    p_values: list[float] | Any,
    method: str = "holm",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Apply multiple-comparison correction to a list of p-values.

    Args:
        p_values: Raw (uncorrected) p-values from pairwise tests.
        method:   ``"bonferroni"``, ``"holm"``, or ``"bh"`` (Benjamini-Hochberg).
        alpha:    Family-wise significance level.

    Returns:
        Dict with keys:
          ``method``, ``alpha``, ``p_raw`` (input), ``p_corrected``,
          ``reject`` (boolean array), ``n_tests``.
    """
    p_raw = np.asarray(p_values, dtype=float).reshape(-1)
    m = int(p_raw.size)

    if m == 0:
        return {
            "method": method,
            "alpha": alpha,
            "p_raw": [],
            "p_corrected": [],
            "reject": [],
            "n_tests": 0,
        }

    p_corr: np.ndarray[Any, Any]
    p_adj: np.ndarray[Any, Any]

    if method == "bonferroni":
        p_corr = np.minimum(p_raw * m, 1.0)

    elif method == "holm":
        # Holm step-down: sort ascending, multiply by (m - rank), then cummax
        order = np.argsort(p_raw)
        p_sorted = p_raw[order]
        p_adj = np.empty(m, dtype=float)
        for i, (k, p) in enumerate(zip(range(m, 0, -1), p_sorted)):
            p_adj[i] = min(k * p, 1.0)
        # Enforce monotonicity via cumulative max
        p_adj = np.maximum.accumulate(p_adj)
        p_corr = np.empty(m, dtype=float)
        p_corr[order] = p_adj

    elif method == "bh":
        # Benjamini-Hochberg: sort descending, multiply by m / rank, then cummin
        order = np.argsort(p_raw)[::-1]
        p_sorted = p_raw[order]
        p_adj = np.empty(m, dtype=float)
        ranks_desc = np.arange(m, 0, -1, dtype=float)
        p_adj = np.minimum(p_sorted * m / ranks_desc, 1.0)
        # Enforce monotonicity via cumulative min (going from high to low rank)
        p_adj = np.minimum.accumulate(p_adj)
        p_corr = np.empty(m, dtype=float)
        p_corr[order] = p_adj

    else:
        raise ValueError(f"Unknown method '{method}'.  Choose: bonferroni, holm, bh")

    return {
        "method": method,
        "alpha": alpha,
        "p_raw": p_raw.tolist(),
        "p_corrected": p_corr.tolist(),
        "reject": (p_corr < alpha).tolist(),
        "n_tests": m,
    }


def pairwise_wilcoxon(
    groups: dict[str, Any],
    metric: str = "",
    *,
    correction: str = "holm",
    alpha: float = 0.05,
) -> list[dict[str, Any]]:
    """Run all pairwise Wilcoxon tests with multiple-comparison correction.

    Args:
        groups:     Dict mapping estimator name → per-seed values.
        metric:     Metric name (informational).
        correction: p-value correction method (``"bonferroni"``, ``"holm"``,
                    ``"bh"``).
        alpha:      Family-wise significance level.

    Returns:
        List of dicts, one per pair, each containing:
        ``estimator_a``, ``estimator_b``, ``p_raw``, ``p_corrected``,
        ``reject``, ``statistic``, ``n``,
        ``cohens_d``, ``rank_biserial_r``, ``effect_interpretation``.
    """
    names = list(groups.keys())
    pairs: list[tuple[str, str]] = [
        (names[i], names[j])
        for i in range(len(names))
        for j in range(i + 1, len(names))
    ]

    raw_results = [
        wilcoxon_test(groups[a], groups[b], metric=metric, alpha=1.0) for a, b in pairs
    ]
    p_raw = [r.p_value for r in raw_results]
    corr = correct_pvalues(p_raw, method=correction, alpha=alpha)

    from openfreqbench.stats.effect_sizes import compute_effect_sizes

    output = []
    for idx, ((na, nb), res) in enumerate(zip(pairs, raw_results)):
        p_c = corr["p_corrected"][idx]
        es = compute_effect_sizes(groups[na], groups[nb], metric=metric)
        output.append(
            {
                "estimator_a": na,
                "estimator_b": nb,
                "metric": metric,
                "statistic": res.statistic,
                "p_raw": res.p_value,
                "p_corrected": p_c,
                "reject": bool(p_c < alpha) if math.isfinite(p_c) else False,
                "n": res.n_samples[0] if res.n_samples else 0,
                "correction": correction,
                "cohens_d": es.cohens_d,
                "rank_biserial_r": es.rank_biserial_r,
                "effect_interpretation": es.interpretation,
            },
        )
    return output
