"""Cross-validation checks stable TTE scaling and identifies poor generalization."""

import pytest

from openfreqbench.profiling.complexity_cv import cross_validate_complexity


def test_noisy_linear_profile_has_stable_validation_slope() -> None:
    sizes = [100, 200, 300, 400, 500, 600, 700, 800, 900]
    tte = [1_002, 1_997, 3_003, 3_998, 5_001, 5_997, 7_004, 7_998, 9_002]
    result = cross_validate_complexity(
        sizes,
        tte,
        estimator="linear",
        source="synthetic",
        n_splits=3,
    )
    assert result.n_splits == 3
    assert result.mean_slope_ns_per_sample == pytest.approx(10, rel=0.02)
    assert result.std_slope_ns_per_sample < 0.02
    assert not result.overfit_detected


def test_invalid_fold_count_and_overfit_are_reported() -> None:
    with pytest.raises(ValueError, match="at least three"):
        cross_validate_complexity(
            [1, 2, 3],
            [1, 2, 3],
            estimator="x",
            source="measured",
            n_splits=2,
        )

    # One extreme endpoint dominates the full fit and is isolated in a fold.
    sizes = [1, 2, 3, 4, 5, 6]
    tte = [10, 20, 30, 40, 50, 5_000]
    with pytest.warns(RuntimeWarning, match="possible overfitting"):
        result = cross_validate_complexity(
            sizes,
            tte,
            estimator="outlier",
            source="synthetic",
            n_splits=3,
            overfit_gap=0.1,
        )
    assert result.overfit_detected
    assert result.warnings
