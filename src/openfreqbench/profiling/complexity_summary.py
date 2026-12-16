"""Conservative heuristic complexity labels for measured or synthetic profiles."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal, cast

import numpy as np
from numpy.typing import NDArray

from openfreqbench.profiling.complexity import ProfileSource, fit_complexity

ComplexityClass = Literal["O(1)", "O(N)", "O(N log N)", "O(N^2)", "undetermined"]


@dataclass(frozen=True)
class ComplexitySummary:
    estimator: str
    complexity_class: ComplexityClass
    linear_slope_ns_per_sample: float
    linear_intercept_ns: float
    linear_r_squared: float
    best_candidate_r_squared: float
    candidate_margin: float
    source: ProfileSource
    heuristic: bool = True

    def as_dict(self) -> dict[str, str | float | bool]:
        return asdict(self)


def summarize_complexity(
    input_size: Sequence[int | float],
    tte_ns: Sequence[int | float],
    *,
    estimator: str,
    source: ProfileSource,
    min_r_squared: float = 0.9,
    min_candidate_margin: float = 0.001,
) -> ComplexitySummary:
    """Compare constant, N, N log N, and N² trends, returning unknown if weak.

    Candidate fits include an intercept. Since finite-range scaling can make
    asymptotic classes indistinguishable, ambiguous fits remain
    ``undetermined`` instead of forcing a label.
    """
    for name, value in (
        ("min_r_squared", min_r_squared),
        ("min_candidate_margin", min_candidate_margin),
    ):
        if not np.isfinite(value) or value < 0 or value > 1:
            raise ValueError(f"{name} must be finite and in [0, 1]")
    base = fit_complexity(input_size, tte_ns, estimator=estimator, source=source)
    x = np.asarray(input_size, dtype=np.float64)
    y = np.asarray(tte_ns, dtype=np.float64)
    if np.allclose(y, y[0], rtol=0.01, atol=0):
        return ComplexitySummary(
            estimator,
            "O(1)",
            base.slope_ns_per_sample,
            base.intercept_ns,
            base.r_squared,
            1.0,
            1.0 - base.r_squared,
            source,
        )
    if np.unique(x).size < 4:
        return ComplexitySummary(
            estimator,
            "undetermined",
            base.slope_ns_per_sample,
            base.intercept_ns,
            base.r_squared,
            base.r_squared,
            0.0,
            source,
        )

    candidates: dict[str, NDArray[np.float64]] = {
        "O(1)": np.ones_like(x),
        "O(N)": x,
        "O(N log N)": x * np.log(x),
        "O(N^2)": x**2,
    }
    scores: dict[str, float] = {}
    for label, basis in candidates.items():
        design = np.column_stack((np.ones_like(basis), basis))
        coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
        residual = y - design @ coefficients
        residual_ss = float(np.dot(residual, residual))
        total = y - float(np.mean(y))
        total_ss = float(np.dot(total, total))
        scores[label] = 1.0 if residual_ss <= 1e-24 else 1.0 - residual_ss / total_ss
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    best_label, best_score = ranked[0]
    margin = best_score - ranked[1][1]
    chosen = cast(
        ComplexityClass,
        (
            best_label
            if best_score >= min_r_squared and margin >= min_candidate_margin
            else "undetermined"
        ),
    )
    return ComplexitySummary(
        estimator,
        chosen,
        base.slope_ns_per_sample,
        base.intercept_ns,
        base.r_squared,
        best_score,
        margin,
        source,
    )
