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
    # aggregate
    "aggregate_monte_carlo",
    # intervals
    "bootstrap_ci",
    "bootstrap_ci_mean",
    "bootstrap_ci_median",
    "bootstrap_ci_all_metrics",
    # hypothesis
    "wilcoxon_test",
    "kruskal_test",
    "correct_pvalues",
    "pairwise_wilcoxon",
    # effect sizes
    "cohens_d",
    "rank_biserial_r",
    "compute_effect_sizes",
    # power analysis
    "n_runs_required",
    "detectable_effect_size",
    "power_summary",
    # ranking
    "rank_estimators",
    "rank_stability",
    # models
    "BootstrapCI",
    "HypothesisResult",
    "EffectSizeResult",
    "RankingResult",
]
