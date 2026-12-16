"""Estimator complexity metadata stays optional and exports deterministically."""

import pytest

from openfreqbench.profiling.complexity_registry import (
    collect_complexity_metadata,
    complexity_appendix,
)


def test_registry_reads_optional_attributes_and_renders_stable_appendix() -> None:
    class LinearEstimator:
        name = "linear"
        expected_complexity = "O(N)"

    class LegacyEstimator:
        name = "legacy"

    rows = collect_complexity_metadata([LinearEstimator, LegacyEstimator])
    assert [row.estimator for row in rows] == ["legacy", "linear"]
    assert rows[0].expected_complexity is None
    assert "| linear | O(N) |" in complexity_appendix([LinearEstimator])
    assert not hasattr(LegacyEstimator, "expected_complexity")


def test_registry_rejects_unknown_and_duplicate_metadata() -> None:
    class BadEstimator:
        expected_complexity = "O(N^3)"

    class SameA:
        name = "same"

    class SameB:
        name = "same"

    with pytest.raises(ValueError, match="unsupported"):
        collect_complexity_metadata([BadEstimator])
    with pytest.raises(ValueError, match="duplicate"):
        collect_complexity_metadata([SameA, SameB])


def test_both_frame_controls_declare_complexity():
    from openfreqbench.estimators.frame_spectral import (
        FFTPeakEstimator,
        GoertzelEstimator,
    )

    entries = collect_complexity_metadata((FFTPeakEstimator, GoertzelEstimator))
    assert [(row.estimator, row.expected_complexity) for row in entries] == [
        ("FFTPeakEstimator", "O(N log N)"),
        ("GoertzelEstimator", "O(N)"),
    ]
