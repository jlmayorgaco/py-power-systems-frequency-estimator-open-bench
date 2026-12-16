"""Observed availability delays, declared support, and deadline counts."""

import numpy as np
import pytest

from openfreqbench.metrics.availability import evaluate_availability
from openfreqbench.validation.causality import CausalityDeclaration


def test_three_millisecond_delay_misses_two_millisecond_deadline() -> None:
    report = evaluate_availability(
        [0.010],
        [0.013],
        0.002,
        fs_hz=10_000.0,
        declaration=CausalityDeclaration("causal", "sample"),
    )

    assert report.observed_delay_s[0] == pytest.approx(0.003)
    assert report.declared_support_delay_s[0] == 0.0
    assert report.status == ("late",)
    assert (report.on_time_count, report.late_count, report.unknown_count) == (0, 1, 0)


def test_missing_availability_is_unclassified_and_not_on_time() -> None:
    report = evaluate_availability(
        [0.010, 0.020, None],
        [0.011, None, 0.021],
        [0.002, 0.002, 0.002],
        fs_hz=10_000.0,
        declaration=CausalityDeclaration("causal", "sample"),
    )

    assert report.status == ("on_time", "unknown", "unknown")
    assert (report.on_time_count, report.late_count, report.unknown_count) == (1, 0, 2)
    assert np.isnan(report.observed_delay_s[1:]).all()


def test_declared_future_support_and_block_cadence_contribute_delay() -> None:
    future = evaluate_availability(
        [0.010],
        [0.013],
        0.003,
        fs_hz=1_000.0,
        declaration=CausalityDeclaration("semi-causal", "sample", future_samples=3),
    )
    assert future.declared_support_delay_s[0] == pytest.approx(0.003)
    assert future.support_violation_count == 0
    assert future.status == ("on_time",)

    block = evaluate_availability(
        [0.0],
        [0.003],
        0.003,
        fs_hz=1_000.0,
        declaration=CausalityDeclaration("causal", "block"),
        block_size_samples=4,
    )
    assert block.declared_support_delay_s[0] == pytest.approx(0.003)
    assert block.status == ("on_time",)


def test_invalid_timing_metadata_is_rejected() -> None:
    declaration = CausalityDeclaration("causal", "sample")
    with pytest.raises(ValueError, match="cannot precede"):
        evaluate_availability(
            [0.010],
            [0.009],
            0.002,
            fs_hz=10_000.0,
            declaration=declaration,
        )
    with pytest.raises(ValueError, match="block_size_samples"):
        evaluate_availability(
            [0.010],
            [0.010],
            0.002,
            fs_hz=10_000.0,
            declaration=CausalityDeclaration("causal", "block"),
        )
    with pytest.raises(ValueError, match="deadlines_s"):
        evaluate_availability(
            [0.010],
            [0.011],
            -0.001,
            fs_hz=10_000.0,
            declaration=declaration,
        )
