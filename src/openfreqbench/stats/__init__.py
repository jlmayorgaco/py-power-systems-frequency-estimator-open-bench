"""Statistical analysis: aggregation, intervals, hypothesis tests, effect sizes."""

from openfreqbench.stats.aggregate import aggregate_monte_carlo
from openfreqbench.stats.effect_sizes import (
    cohens_d,
    compute_effect_sizes,
    rank_biserial_r,
)
from openfreqbench.stats.hypothesis import (
    correct_pvalues,
    kruskal_test,
    pairwise_wilcoxon,
    wilcoxon_test,
)
from openfreqbench.stats.intervals import (
    bootstrap_ci,
    bootstrap_ci_all_metrics,
    bootstrap_ci_mean,
    bootstrap_ci_median,
)
from openfreqbench.stats.models import (
    BootstrapCI,
    EffectSizeResult,
    HypothesisResult,
    RankingResult,
)
from openfreqbench.stats.power import (
    detectable_effect_size,
    n_runs_required,
    power_summary,
)
from openfreqbench.stats.ranking import rank_estimators, rank_stability

__all__ = [
    "BootstrapCI",
    "EffectSizeResult",
    "HypothesisResult",
    "RankingResult",
    "aggregate_monte_carlo",
    "bootstrap_ci",
    "bootstrap_ci_all_metrics",
    "bootstrap_ci_mean",
    "bootstrap_ci_median",
    "cohens_d",
    "compute_effect_sizes",
    "correct_pvalues",
    "detectable_effect_size",
    "kruskal_test",
    "n_runs_required",
    "pairwise_wilcoxon",
    "power_summary",
    "rank_biserial_r",
    "rank_estimators",
    "rank_stability",
    "wilcoxon_test",
]
