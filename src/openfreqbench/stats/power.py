"""
openfreqbench/stats/power.py

Monte Carlo power-analysis helper (OFB-028).

Purpose
────────
Before running a benchmark, how many Monte Carlo seeds (n_runs) do you need
to reliably detect a difference between two estimators?

This module answers that question for three scenarios:

  1. Two-sample t-test / Welch (parametric baseline):
     ``n_runs_required(effect_size_d, alpha, power)``

  2. Wilcoxon signed-rank (nonparametric; apply 1.15* inflation):
     ``n_runs_required(..., test="wilcoxon")``

  3. Cohen's d reverse lookup — given observed n and alpha, what minimum d
     can be detected with the desired power?
     ``detectable_effect_size(n, alpha, power)``

Assumptions and limitations
─────────────────────────────
* The formula is derived for normally-distributed metric distributions.
  Real benchmark metrics (RMSE, FE) are approximately log-normal.  The
  estimates are conservative for light-tailed distributions and may
  under-estimate n for heavy-tailed ones.
* The nonparametric (Wilcoxon) adjustment uses the asymptotic efficiency
  factor 1/0.864 ≈ 1.157 relative to the two-sample t-test for normal data.
  This is a lower bound; actual efficiency loss can be higher for
  non-normal distributions.
* For very small effect sizes (|d| < 0.1), required n grows extremely large
  and the normal approximation becomes unreliable.  Consider pilot studies.

References
───────────
- Cohen, J. (1988). Statistical Power Analysis for the Behavioral Sciences.
- Hollander & Wolfe (1999). Nonparametric Statistical Methods, §4.
"""

from __future__ import annotations

import math
from typing import Literal


def _z(p: float) -> float:
    """Inverse normal CDF (quantile function) for probability p.

    Uses ``scipy.special.ndtri`` when available; falls back to Peter Acklam's
    rational approximation (max absolute error < 4.5e-4) otherwise.
    """
    if p <= 0.0 or p >= 1.0:
        raise ValueError(f"Probability must be in (0, 1), got {p}")
    try:
        from scipy.special import ndtri  # type: ignore[import]

        return float(ndtri(p))
    except ImportError:
        pass
    # Acklam rational approximation
    p_low, p_high = 0.02425, 1.0 - 0.02425
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )

    def _rat(q: float, num: tuple, den: tuple) -> float:
        n = num[0]
        for coef in num[1:]:
            n = n * q + coef
        dn = 1.0
        for coef in den:
            dn = dn * q + coef
        return n / dn

    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return _rat(q, c, d)
    elif p <= p_high:
        q = p - 0.5
        r = q * q
        return _rat(r, a, b) * q
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -_rat(q, c, d)


def n_runs_required(
    effect_size_d: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    test: Literal["t_test", "wilcoxon"] = "t_test",
    two_sided: bool = True,
) -> int:
    """Estimate the number of Monte Carlo runs required to detect an effect.

    Uses Cohen's formula for a two-sample test with equal group sizes.
    One "run" yields one scalar metric observation per estimator, so the
    required sample size equals the required number of seeds.

    Args:
        effect_size_d: Expected Cohen's d (standardised mean difference).
                       Use :func:`openfreqbench.stats.effect_sizes.cohens_d`
                       on pilot data to obtain an estimate.
        alpha:         Type-I error rate (significance level).  Common: 0.05.
        power:         Desired power (1 - Type-II error).  Common: 0.80, 0.90.
        test:          ``"t_test"`` (parametric) or ``"wilcoxon"`` (nonparametric,
                       applies 1.157* inflation factor).
        two_sided:     If True, use two-sided alpha/2 threshold.

    Returns:
        Minimum n per group (= number of MC seeds) as an integer.
        Returns ``math.inf`` as ``int`` is impossible (1) if d == 0, or
        a very large integer for near-zero d.

    Raises:
        ValueError: if alpha, power, or effect_size_d are out of valid range.
    """
    if effect_size_d <= 0.0:
        raise ValueError(f"effect_size_d must be > 0, got {effect_size_d}")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    if not (0.0 < power < 1.0):
        raise ValueError(f"power must be in (0, 1), got {power}")

    alpha_crit = alpha / 2.0 if two_sided else alpha
    z_alpha = _z(1.0 - alpha_crit)
    z_beta = _z(power)

    # Cohen's formula: n = 2 * ((z_alpha + z_β) / d)^2
    n_float = 2.0 * ((z_alpha + z_beta) / effect_size_d) ** 2

    if test == "wilcoxon":
        # Asymptotic efficiency of Wilcoxon vs. t-test under normality ≈ 0.864
        n_float /= 0.864

    return max(2, math.ceil(n_float))


def detectable_effect_size(
    n_per_group: int,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
    test: Literal["t_test", "wilcoxon"] = "t_test",
    two_sided: bool = True,
) -> float:
    """Minimum detectable Cohen's d given sample size and design parameters.

    The inverse of :func:`n_runs_required`.

    Args:
        n_per_group: Number of MC runs per estimator.
        alpha:       Type-I error rate.
        power:       Desired power.
        test:        ``"t_test"`` or ``"wilcoxon"``.
        two_sided:   If True, use two-sided alpha/2 threshold.

    Returns:
        Minimum detectable Cohen's d as a float.
    """
    if n_per_group < 2:
        raise ValueError(f"n_per_group must be ≥ 2, got {n_per_group}")
    if not (0.0 < alpha < 1.0):
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    if not (0.0 < power < 1.0):
        raise ValueError(f"power must be in (0, 1), got {power}")

    alpha_crit = alpha / 2.0 if two_sided else alpha
    z_alpha = _z(1.0 - alpha_crit)
    z_beta = _z(power)

    n = float(n_per_group)
    if test == "wilcoxon":
        n *= 0.864  # effective sample size under Wilcoxon

    return (z_alpha + z_beta) / math.sqrt(n / 2.0)


def power_summary(
    n_per_group: int,
    effect_sizes_d: list[float] | None = None,
    *,
    alpha: float = 0.05,
    test: Literal["t_test", "wilcoxon"] = "t_test",
) -> dict[str, object]:
    """Return a quick power summary for a given n and design.

    Args:
        n_per_group:      Number of MC runs per estimator.
        effect_sizes_d:   Effect sizes to report power for.
                          Defaults to standard benchmarks (0.2, 0.5, 0.8).
        alpha:            Significance level.
        test:             Test family.

    Returns:
        Dict with ``n_per_group``, ``alpha``, ``test``,
        ``min_detectable_d_80pct``, ``min_detectable_d_90pct``,
        ``power_by_d`` (list of dicts for each requested effect size).
    """
    if effect_sizes_d is None:
        effect_sizes_d = [0.2, 0.5, 0.8]

    def _cdf(x: float) -> float:
        """Standard normal CDF via scipy or math.erfc fallback."""
        try:
            from scipy.special import ndtr  # type: ignore[import]

            return float(ndtr(x))
        except ImportError:
            return 0.5 * math.erfc(-x / math.sqrt(2.0))

    def _power_at_d(d: float) -> float:
        """Compute achieved power for given d and n."""
        n = float(n_per_group)
        if test == "wilcoxon":
            n *= 0.864
        ncp = d * math.sqrt(n / 2.0)
        alpha_crit = alpha / 2.0
        z_alpha = _z(1.0 - alpha_crit)
        power = _cdf(ncp - z_alpha)
        return min(float(power), 1.0)

    power_by_d = [{"d": d, "power": round(_power_at_d(d), 4)} for d in effect_sizes_d]

    return {
        "n_per_group": n_per_group,
        "alpha": alpha,
        "test": test,
        "min_detectable_d_80pct": round(
            detectable_effect_size(n_per_group, alpha=alpha, power=0.80, test=test),
            4,
        ),
        "min_detectable_d_90pct": round(
            detectable_effect_size(n_per_group, alpha=alpha, power=0.90, test=test),
            4,
        ),
        "power_by_d": power_by_d,
    }
