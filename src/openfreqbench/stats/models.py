"""
openfreqbench/stats/models.py

Statistical result dataclasses shared across the stats package.

Run-level vs trace-level uncertainty
─────────────────────────────────────
OpenFreqBench produces two kinds of variation:

  * **Trace-level** — within a single waveform (e.g. transient RMSE window).
    Captured by the metrics in ``compute_metrics()``.
  * **Run-level** — variation of a scalar metric *across* Monte Carlo seeds.
    Captured here: each bootstrap resample draws from the N-seed population.

``BootstrapCI`` always applies to run-level populations (one value per seed).
Never bootstrap within a single trace; that conflates two independent sources
of uncertainty.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BootstrapCI:
    """Bootstrap confidence interval for a run-level scalar metric.

    Attributes:
        metric:   Metric name (e.g. ``"RMSE_HZ"``).
        statistic: Name of the aggregate statistic (e.g. ``"mean"``, ``"median"``).
        lo:       Lower bound of the interval.
        hi:       Upper bound of the interval.
        level:    Confidence level (percent, e.g. 95.0).
        n_valid:  Number of valid (non-NaN) seeds used.
        n_boot:   Number of bootstrap resamples.
    """

    metric: str
    statistic: str
    lo: float
    hi: float
    level: float
    n_valid: int
    n_boot: int


@dataclass(frozen=True)
class HypothesisResult:
    """Result of a single hypothesis test between two estimator distributions.

    Attributes:
        test:       Name of the test (e.g. ``"wilcoxon"``, ``"kruskal"``).
        metric:     Metric on which the test was performed.
        statistic:  Test statistic value.
        p_value:    Raw (uncorrected) p-value.
        alpha:      Significance level used for the ``significant`` flag.
        significant: ``True`` if ``p_value < alpha``.
        n_samples:  Tuple of sample sizes (one per group).
        meta:       Any extra test-specific fields.
    """

    test: str
    metric: str
    statistic: float
    p_value: float
    alpha: float
    significant: bool
    n_samples: tuple[int, ...]
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EffectSizeResult:
    """Paired effect-size measures between two estimator distributions.

    Attributes:
        metric:           Metric name.
        cohens_d:         Pooled Cohen's d (positive = group A > group B).
        rank_biserial_r:  Rank-biserial correlation (nonparametric; range -1..+1).
        n_a:              Sample size of group A.
        n_b:              Sample size of group B.
        interpretation:   Verbal label (``"negligible"``, ``"small"``,
                          ``"medium"``, ``"large"``) based on |d|.
    """

    metric: str
    cohens_d: float
    rank_biserial_r: float
    n_a: int
    n_b: int
    interpretation: str


@dataclass(frozen=True)
class RankingResult:
    """Rank-stability summary across scenarios or seeds.

    Attributes:
        estimators:   Ordered list of estimator names (rank 1 = best).
        ranks:        Dict mapping estimator name → mean rank (lower = better).
        kendalls_w:   Kendall's W coefficient of concordance (0..1).
                      High W means estimators rank consistently across scenarios.
        mean_spearman: Mean pairwise Spearman rho across scenario pairs.
        n_scenarios:  Number of scenarios / columns used.
    """

    estimators: list[str]
    ranks: dict[str, float]
    kendalls_w: float
    mean_spearman: float
    n_scenarios: int
