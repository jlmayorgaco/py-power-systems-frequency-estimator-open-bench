"""Exact statistics, paired-seed identity, and empty-coverage plot checks."""

from pathlib import Path

import numpy as np
import pytest

from openfreqbench.plotting.mc_bands import (
    MCPairedDifference,
    _build_figure,
    plot_mc_bands,
    summarize_temporal_band,
)


def test_temporal_percentiles_and_counts_match_known_valid_samples() -> None:
    time = np.array([0.0, 0.1, 0.2])
    values = {
        101: np.array([0.0, 10.0, np.nan]),
        202: np.array([10.0, 20.0, 5.0]),
        303: np.array([20.0, 30.0, 9.0]),
        404: np.array([30.0, np.nan, 13.0]),
    }
    valid = {
        101: np.array([True, True, False]),
        202: np.array([True, True, True]),
        303: np.array([True, True, True]),
        404: np.array([True, False, True]),
    }

    band = summarize_temporal_band(time, values, valid)

    np.testing.assert_array_equal(band.valid_count, [4, 3, 3])
    for index, expected_values in enumerate(
        ([0, 10, 20, 30], [10, 20, 30], [5, 9, 13]),
    ):
        expected = np.percentile(expected_values, [10, 50, 90])
        np.testing.assert_allclose(
            [band.p10[index], band.p50[index], band.p90[index]],
            expected,
        )


def test_paired_plot_preserves_seed_order_and_marks_only_invalid_pairs() -> None:
    band = summarize_temporal_band(
        [0.0, 0.1, 0.2],
        {41: [1.0, 2.0, 3.0], 7: [2.0, 3.0, 4.0], 900: [3.0, 4.0, 5.0]},
        {41: [True, True, True], 7: [True, False, True], 900: [True, True, True]},
    )
    paired = MCPairedDifference(
        (41, 7, 900),
        np.array([-0.2, np.nan, 0.1]),
        np.array([True, False, True]),
    )
    figure = _build_figure(
        band,
        paired,
        method_label="EKF_Freq",
        difference_label="EKF - ZC",
        window_label="100 ms",
    )
    try:
        pair_axis = figure.axes[1]
        assert [label.get_text() for label in pair_axis.get_xticklabels()] == [
            "41",
            "7",
            "900",
        ]
        assert paired.excluded_seeds == (7,)
        valid_offsets = np.asarray(pair_axis.collections[0].get_offsets(), dtype=float)
        excluded_offsets = np.asarray(
            pair_axis.collections[1].get_offsets(),
            dtype=float,
        )
        np.testing.assert_array_equal(valid_offsets, [[0, -0.2], [2, 0.1]])
        np.testing.assert_array_equal(excluded_offsets[:, 0], [1])
        assert np.isfinite(excluded_offsets[:, 1]).all()
        assert pair_axis.collections[1].get_label() == "Excluded: invalid/missing pair"
    finally:
        figure.clear()


def test_no_valid_temporal_or_paired_data_is_explicit(tmp_path: Path) -> None:
    band = summarize_temporal_band(
        [0.0, 0.1, 0.2],
        {11: [np.nan, np.nan, np.nan], 12: [1.0, 2.0, 3.0]},
        {11: [False, False, False], 12: [False, False, False]},
    )
    paired = MCPairedDifference(
        (11, 12),
        np.array([np.nan, np.nan]),
        np.array([False, False]),
    )
    figure = _build_figure(
        band,
        paired,
        method_label="EKF_Freq",
        difference_label="EKF - ZC",
        window_label="100 ms",
    )
    try:
        assert any(
            "No valid temporal samples" in text.get_text()
            for text in figure.axes[0].texts
        )
        assert any(
            "No valid paired differences" in text.get_text()
            for text in figure.axes[1].texts
        )
        assert not figure.axes[0].collections
    finally:
        figure.clear()

    output = plot_mc_bands(band, paired, tmp_path / "empty-coverage.png")
    assert output.is_file()


def test_rejects_misaligned_or_nonmonotonic_data() -> None:
    with pytest.raises(ValueError, match="same nonempty seed set"):
        summarize_temporal_band([0.0, 0.1], {1: [1.0, 2.0]}, {2: [True, True]})
    with pytest.raises(ValueError, match="strictly increasing"):
        summarize_temporal_band([0.0, 0.0], {1: [1.0, 2.0]}, {1: [True, True]})
    with pytest.raises(ValueError, match="distinct"):
        MCPairedDifference((1, 1), np.array([0.0, 0.1]), np.array([True, True]))
