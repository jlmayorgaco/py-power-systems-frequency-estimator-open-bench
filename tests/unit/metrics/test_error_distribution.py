"""Error distribution, tail, mask, and evidence-count checks."""

from typing import cast

import numpy as np
import pytest

from openfreqbench.metrics.error_distribution import summarize_error_distribution
from openfreqbench.metrics.event_windows import Window


def test_signed_bias_absolute_extreme_and_percentile_order() -> None:
    result = summarize_error_distribution(
        [58.0, 60.0, 64.0],
        [60.0, 60.0, 60.0],
        [True, True, True],
        fs_hz=1_000.0,
        event_s=0.0,
        window=Window("known", 0.0, 0.003),
    )

    assert result.status == "ok"
    assert result.errors_hz.tolist() == [-2.0, 0.0, 4.0]
    assert result.sample_indices.tolist() == [0, 1, 2]
    assert result.bias_hz == pytest.approx(2.0 / 3.0)
    assert result.abs_p95_hz is not None
    assert result.abs_p99_hz is not None
    assert result.abs_p995_hz is not None
    assert result.abs_max_hz is not None
    assert (
        result.abs_p95_hz
        <= result.abs_p99_hz
        <= result.abs_p995_hz
        <= result.abs_max_hz
    )
    assert result.abs_max_hz == 4.0
    assert result.valid == 3 and result.expected == result.observed == 3


def test_cvar_includes_all_ties_at_empirical_cutoff() -> None:
    result = summarize_error_distribution(
        [61.0, 62.0, 63.0, 57.0, 63.0],
        [60.0] * 5,
        [True] * 5,
        fs_hz=1_000.0,
        event_s=0.0,
        window=Window("ties", 0.0, 0.005),
        cvar_level=50.0,
    )

    assert result.cvar_level == 50.0
    assert result.cvar_abs_hz == 3.0
    assert result.cvar_tail_count == 3


def test_missing_reference_returns_counts_without_zero_statistics() -> None:
    result = summarize_error_distribution(
        [1.0, 2.0, 3.0],
        [np.nan, np.nan, np.nan],
        [True, True, True],
        fs_hz=1_000.0,
        event_s=0.0,
        window=Window("no-reference", 0.0, 0.003),
    )

    assert result.status == "no_reference"
    assert result.reference_finite == result.valid == 0
    assert result.invalid == 3
    assert result.bias_hz is None
    assert result.abs_p95_hz is None
    assert result.abs_max_hz is None
    assert result.cvar_abs_hz is None


def test_masked_samples_and_short_window_remain_visible_in_counts() -> None:
    partial = summarize_error_distribution(
        [61.0, 60.0, 62.0],
        [60.0, 60.0, 60.0],
        [True, False, True],
        fs_hz=1_000.0,
        event_s=0.0,
        window=Window("partial", 0.0, 0.003),
    )
    assert partial.status == "partial"
    assert partial.valid == 2 and partial.invalid == 1
    assert partial.errors_hz.tolist() == [1.0, 2.0]

    censored = summarize_error_distribution(
        [61.0, 62.0],
        [60.0, 60.0],
        [True, True],
        fs_hz=1_000.0,
        event_s=0.0,
        window=Window("censored", 0.0, 0.004),
    )
    assert censored.status == "incomplete"
    assert censored.expected == 4 and censored.observed == 2
    assert censored.valid == 2 and censored.abs_max_hz == 2.0


def test_insufficient_and_invalid_inputs_are_reported() -> None:
    insufficient = summarize_error_distribution(
        [61.0, 60.0],
        [60.0, 60.0],
        [True, False],
        fs_hz=1_000.0,
        event_s=0.0,
        window=Window("one-sample", 0.0, 0.002),
    )
    assert insufficient.status == "insufficient"
    assert insufficient.valid == 1
    assert insufficient.bias_hz is None

    with pytest.raises(ValueError, match="boolean"):
        summarize_error_distribution(
            [1.0, 2.0],
            [1.0, 2.0],
            cast(list[bool], [1, 1]),
            fs_hz=1_000.0,
            event_s=0.0,
            window=Window("bad-mask", 0.0, 0.002),
        )
