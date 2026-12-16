"""Heuristic class labels need sufficient fit quality and separation."""

import math

import pytest

from openfreqbench.profiling.complexity_summary import summarize_complexity


@pytest.mark.parametrize(
    ("label", "tte"),
    [
        ("O(1)", [100] * 7),
        ("O(N)", [10, 20, 40, 80, 160, 320, 640]),
        ("O(N log N)", [n * math.log(n) for n in [10, 20, 40, 80, 160, 320, 640]]),
        ("O(N^2)", [n**2 for n in [10, 20, 40, 80, 160, 320, 640]]),
    ],
)
def test_known_growth_shapes_get_heuristic_class(label, tte) -> None:
    sizes = [10, 20, 40, 80, 160, 320, 640]
    summary = summarize_complexity(sizes, tte, estimator="shape", source="synthetic")
    assert summary.complexity_class == label
    assert summary.heuristic
    assert summary.source == "synthetic"


def test_ambiguous_fit_remains_undetermined() -> None:
    summary = summarize_complexity(
        [10, 20, 30],
        [15, 33, 51],
        estimator="few-points",
        source="measured",
    )
    assert summary.complexity_class == "undetermined"


def test_classifier_rejects_bad_threshold() -> None:
    with pytest.raises(ValueError, match="min_r_squared"):
        summarize_complexity(
            [1, 2],
            [1, 2],
            estimator="x",
            source="measured",
            min_r_squared=2,
        )
