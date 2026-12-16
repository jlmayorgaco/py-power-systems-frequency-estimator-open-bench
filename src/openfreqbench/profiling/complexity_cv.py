"""Deterministic k-fold validation for linear complexity profiles."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import warnings

import numpy as np

from openfreqbench.profiling.complexity import ProfileSource, fit_complexity


@dataclass(frozen=True)
class ComplexityCVResult:
    estimator: str
    n_splits: int
    mean_validation_r_squared: float
    std_validation_r_squared: float
    mean_slope_ns_per_sample: float
    std_slope_ns_per_sample: float
    source: ProfileSource
    overfit_detected: bool
    warnings: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def cross_validate_complexity(
    input_size: list[int | float] | tuple[int | float, ...],
    tte_ns: list[int | float] | tuple[int | float, ...],
    *,
    estimator: str,
    source: ProfileSource,
    n_splits: int = 3,
    overfit_gap: float = 0.2,
) -> ComplexityCVResult:
    """Evaluate holdout R² with deterministic size-stratified folds.

    Rows are sorted by input size and distributed round-robin among folds. An
    overfit warning is reported if mean holdout R² is negative or falls more
    than ``overfit_gap`` below the fit on the full dataset.
    """
    if type(n_splits) is not int or n_splits < 3:
        raise ValueError("n_splits must be an integer of at least three")
    if not np.isfinite(overfit_gap) or overfit_gap < 0:
        raise ValueError("overfit_gap must be finite and nonnegative")
    x = np.asarray(input_size, dtype=np.float64)
    y = np.asarray(tte_ns, dtype=np.float64)
    if x.ndim != 1 or y.ndim != 1 or x.shape != y.shape or x.size < n_splits:
        raise ValueError(
            "matching 1D input vectors must contain at least n_splits rows",
        )
    full = fit_complexity(x.tolist(), y.tolist(), estimator=estimator, source=source)
    order = np.argsort(x, kind="stable")
    fold_ids = np.empty(x.size, dtype=np.int64)
    fold_ids[order] = np.arange(x.size) % n_splits
    validation_scores: list[float] = []
    slopes: list[float] = []
    for fold in range(n_splits):
        valid = fold_ids == fold
        train = ~valid
        fit = fit_complexity(
            x[train].tolist(),
            y[train].tolist(),
            estimator=estimator,
            source=source,
        )
        prediction = fit.slope_ns_per_sample * x[valid] + fit.intercept_ns
        observed = y[valid]
        residual_ss = float(np.sum((observed - prediction) ** 2))
        total_ss = float(np.sum((observed - float(np.mean(observed))) ** 2))
        score = (
            1.0
            if total_ss == 0 and residual_ss == 0
            else (0.0 if total_ss == 0 else 1.0 - residual_ss / total_ss)
        )
        validation_scores.append(score)
        slopes.append(fit.slope_ns_per_sample)
    mean_r2 = float(np.mean(validation_scores))
    std_r2 = float(np.std(validation_scores))
    mean_slope = float(np.mean(slopes))
    std_slope = float(np.std(slopes))
    warnings_found: list[str] = []
    if mean_r2 < 0 or full.r_squared - mean_r2 > overfit_gap:
        warnings_found.append(
            "cross-validation indicates possible overfitting: "
            f"full R2={full.r_squared:.4f}, mean validation R2={mean_r2:.4f}",
        )
        warnings.warn(warnings_found[0], RuntimeWarning, stacklevel=2)
    return ComplexityCVResult(
        estimator,
        n_splits,
        mean_r2,
        std_r2,
        mean_slope,
        std_slope,
        source,
        bool(warnings_found),
        tuple(warnings_found),
    )
