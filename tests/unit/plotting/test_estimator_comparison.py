"""Comparison plots preserve per-method validity and reject unaligned traces."""

from pathlib import Path
from typing import cast

import numpy as np
import pytest

from openfreqbench.plotting.estimator_comparison import (
    FrequencyTrace,
    _build_figure,
    plot_estimator_comparison,
)


def _traces() -> tuple[FrequencyTrace, dict[str, FrequencyTrace]]:
    time = np.arange(5, dtype=float) * 0.01
    reference = FrequencyTrace(time, [60.0, 60.1, 60.2, 60.3, 60.4], [True] * 5)
    estimates = {
        "EKF_Freq": FrequencyTrace(
            time,
            [60.2, np.nan, 60.0, 60.4, 60.5],
            [True, False, True, True, True],
        ),
        "ZeroCrossing": FrequencyTrace(
            time,
            [59.9, 60.0, np.nan, 60.5, 60.3],
            [True, True, False, True, True],
        ),
    }
    return reference, estimates


def test_lines_keep_mask_gaps_and_errors_use_valid_intersection(tmp_path: Path) -> None:
    reference, estimates = _traces()
    figure = _build_figure(
        reference,
        estimates,
        scenario_id="IBR_Fault_v1",
        event_s=0.02,
    )
    try:
        frequency_axis, error_axis = figure.axes
        assert [line.get_label() for line in frequency_axis.lines[:3]] == [
            "Reference [Hz]",
            "EKF_Freq [Hz] (gaps = invalid)",
            "ZeroCrossing [Hz] (gaps = invalid)",
        ]
        np.testing.assert_allclose(
            np.asarray(frequency_axis.lines[1].get_ydata(), dtype=float),
            [60.2, np.nan, 60.0, 60.4, 60.5],
        )
        np.testing.assert_allclose(
            np.asarray(error_axis.lines[0].get_ydata(), dtype=float),
            [0.2, np.nan, -0.2, 0.1, 0.1],
        )
        np.testing.assert_allclose(
            np.asarray(error_axis.lines[1].get_ydata(), dtype=float),
            [-0.1, -0.1, np.nan, 0.2, -0.1],
        )
        assert "only samples valid for both" in error_axis.texts[0].get_text()
    finally:
        figure.clear()

    output = plot_estimator_comparison(
        reference,
        estimates,
        tmp_path / "comparison.png",
        scenario_id="IBR_Fault_v1",
        event_s=0.02,
    )
    assert output.is_file()


def test_incompatible_time_grid_is_rejected() -> None:
    reference, estimates = _traces()
    estimates["bad"] = FrequencyTrace(
        np.array([0.0, 0.01, 0.021, 0.03, 0.04]),
        np.full(5, 60.0),
        np.ones(5, dtype=bool),
    )

    with pytest.raises(ValueError, match="same time base"):
        plot_estimator_comparison(reference, estimates, Path("unused.png"))


def test_valid_samples_must_be_finite_and_mask_boolean() -> None:
    time = np.array([0.0, 0.01, 0.02])
    with pytest.raises(ValueError, match="must be finite"):
        FrequencyTrace(time, [60.0, np.nan, 60.0], [True, True, True])
    with pytest.raises(ValueError, match="boolean"):
        FrequencyTrace(time, [60.0, 60.0, 60.0], cast(list[bool], [1, 0, 1]))
