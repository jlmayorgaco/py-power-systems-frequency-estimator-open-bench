"""Complexity figures have stable labels, ordering, and scale metadata."""

import pytest

from openfreqbench.profiling.complexity import fit_complexity
from openfreqbench.profiling.complexity_plot import plot_complexity_curves


def test_linear_and_loglog_figures_have_ordered_legend_and_fixed_size() -> None:
    data = {
        "zeta": ([10, 20, 40], [15_000, 25_000, 45_000]),
        "alpha": ([10, 20, 40], [30_000, 50_000, 90_000]),
    }
    fits = {
        name: fit_complexity(x, y, estimator=name, source="measured")
        for name, (x, y) in data.items()
    }
    figure, axes = plot_complexity_curves(data, fits)
    assert tuple(figure.get_size_inches()) == pytest.approx((8, 5))
    labels = [text.get_text() for text in axes.get_legend().get_texts()]
    assert labels[0].startswith("alpha data")
    assert "R²=" in labels[1]
    log_figure, log_axes = plot_complexity_curves(data, fits, scale="log-log")
    assert log_axes.get_xscale() == log_axes.get_yscale() == "log"
    assert tuple(log_figure.get_size_inches()) == pytest.approx((8, 5))


def test_loglog_rejects_nonpositive_measured_values() -> None:
    data = {"method": ([0, 1], [1, 2])}
    fit = fit_complexity([1, 2], [1, 2], estimator="method", source="measured")
    with pytest.raises(ValueError, match="positive"):
        plot_complexity_curves(data, {"method": fit}, scale="log-log")
