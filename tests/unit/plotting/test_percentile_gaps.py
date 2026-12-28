"""Percentile and plotting coverage under partial or missing support."""

from pathlib import Path
import warnings

import numpy as np
import pytest

from openfreqbench.plotting import scenario_plots
from openfreqbench.plotting.mc_bands import finite_percentiles


def test_band_with_unobserved_timestamps() -> None:
    x = np.array([[np.nan, 59, 60, np.inf], [np.nan, 61, np.nan, -np.inf]])
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        band = finite_percentiles(x, (5, 95))
        empty = finite_percentiles(np.empty((0, 3)), (5, 95))
    assert np.isnan(empty).all()
    assert np.isnan(band[:, [0, 3]]).all()
    np.testing.assert_allclose(band[:, 1:3], [[59.1, 60], [60.9, 60]])


@pytest.mark.parametrize("has_trace", [True, False])
def test_gaps_remain_visible_without_clipping_a_biased_trace(
    has_trace: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t = np.linspace(0, 1, 10)
    ref = np.full_like(t, 60)
    trace = np.full_like(t, np.nan)
    if has_trace:
        trace[2:] = 45
    trial = np.full_like(t, np.nan)
    axes = []

    def capture(fig, path):
        axes.append(fig.axes[0])
        scenario_plots.plt.close(fig)
        return path

    monkeypatch.setattr(scenario_plots, "_save", capture)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        scenario_plots.plot_frequency_tracking(
            t,
            ref,
            trace,
            [trial],
            0,
            tmp_path / "track.png",
        )
        scenario_plots.plot_frequency_error(
            t,
            ref,
            trace,
            [trial],
            0,
            tmp_path / "error.png",
        )
    assert "unavailable" in axes[1].texts[0].get_text()
    if has_trace:
        assert axes[0].get_ylim()[0] < 45 < 60 < axes[0].get_ylim()[1]
        assert axes[1].get_ylim()[0] < -15
