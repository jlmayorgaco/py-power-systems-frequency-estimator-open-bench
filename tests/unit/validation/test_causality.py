"""Prefix and cadence checks for declared estimator causality."""

import numpy as np
import pytest

from openfreqbench.validation.causality import (
    CausalityDeclaration,
    compare_block_to_samplewise,
    compare_prefixes,
)


def test_current_sample_copy_passes_prefixes_of_ten_and_twenty() -> None:
    samples = np.arange(32, dtype=float)
    declaration = CausalityDeclaration("causal", "sample")

    result = compare_prefixes(lambda values: values, samples, [10, 20], declaration)

    assert result.passed
    assert result.checked_samples == 30
    assert result.mismatch_indices == ()
    assert result.max_abs_difference == 0.0


def test_using_final_sample_for_whole_output_fails_when_suffix_changes() -> None:
    samples = np.arange(32, dtype=float)
    declaration = CausalityDeclaration("non-causal", "block", future_samples=1)

    result = compare_prefixes(
        lambda values: np.full(values.shape, values[-1]),
        samples,
        [10, 20],
        declaration,
    )

    assert not result.passed
    assert result.mismatch_indices
    assert result.max_abs_difference == 22.0


def test_declared_one_sample_lookahead_passes_for_one_sample_shift() -> None:
    samples = np.arange(32, dtype=float)
    declaration = CausalityDeclaration("semi-causal", "block", future_samples=1)

    result = compare_prefixes(
        lambda values: np.concatenate((values[1:], values[-1:])),
        samples,
        [10, 20],
        declaration,
    )

    assert result.passed
    assert result.checked_samples == 28


def test_block_and_samplewise_outputs_are_compared_with_tolerance() -> None:
    samples = np.linspace(-1.0, 1.0, 16)
    declaration = CausalityDeclaration("causal", "block")
    streamed: list[float] = []
    result = compare_block_to_samplewise(
        lambda values: values + 1e-10,
        lambda value: streamed.append(value) or value,
        samples,
        declaration,
        atol=1e-9,
    )

    assert result.passed
    assert result.checked_samples == samples.size


def test_negative_future_budget_is_rejected() -> None:
    with pytest.raises(ValueError, match="nonnegative"):
        CausalityDeclaration("causal", "sample", future_samples=-1)


def test_inconsistent_mode_budget_is_rejected() -> None:
    with pytest.raises(ValueError, match="zero future"):
        CausalityDeclaration("causal", "sample", future_samples=1)
    with pytest.raises(ValueError, match="allow future"):
        CausalityDeclaration("semi-causal", "block")


def test_comparison_rejects_wrong_shape_and_cadence() -> None:
    samples = np.arange(8, dtype=float)
    with pytest.raises(ValueError, match="one output"):
        compare_prefixes(
            lambda values: values[:-1],
            samples,
            [4],
            CausalityDeclaration("causal", "sample"),
        )
    with pytest.raises(ValueError, match="block cadence"):
        compare_block_to_samplewise(
            lambda values: values,
            lambda value: value,
            samples,
            CausalityDeclaration("causal", "sample"),
        )
