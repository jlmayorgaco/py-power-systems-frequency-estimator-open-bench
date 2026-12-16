"""Small deterministic plotting helper for TTE-versus-input calibration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from matplotlib.axes import Axes
from matplotlib.figure import Figure
import numpy as np

from openfreqbench.profiling.complexity import ComplexityFit
from openfreqbench.profiling.complexity_summary import ComplexitySummary


def plot_complexity_curves(
    profiles: Mapping[str, tuple[Sequence[int | float], Sequence[int | float]]],
    fits: Mapping[str, ComplexityFit],
    *,
    scale: Literal["linear", "log-log"] = "linear",
    classifications: Mapping[str, ComplexitySummary] | None = None,
) -> tuple[Figure, Axes]:
    """Plot measured TTE in milliseconds and each estimator's fitted trend."""
    if not profiles:
        raise ValueError("at least one estimator profile is required")
    if scale not in ("linear", "log-log"):
        raise ValueError("scale must be 'linear' or 'log-log'")
    if set(profiles) != set(fits):
        raise ValueError("profiles and fit estimator names must match exactly")

    figure = Figure(figsize=(8.0, 5.0), constrained_layout=True)
    axes = figure.subplots()
    if scale == "log-log":
        axes.set_xscale("log")
        axes.set_yscale("log")
    for estimator in sorted(profiles):
        sizes = np.asarray(profiles[estimator][0], dtype=np.float64)
        tte_ms = np.asarray(profiles[estimator][1], dtype=np.float64) / 1_000_000
        if sizes.ndim != 1 or tte_ms.shape != sizes.shape or sizes.size == 0:
            raise ValueError(f"profile {estimator!r} must contain matching 1D vectors")
        if not np.all(np.isfinite(sizes)) or not np.all(np.isfinite(tte_ms)):
            raise ValueError(f"profile {estimator!r} must contain finite values")
        if scale == "log-log" and (np.any(sizes <= 0) or np.any(tte_ms <= 0)):
            raise ValueError("log-log profiles require positive sizes and TTE values")
        fit = fits[estimator]
        order = np.argsort(sizes, kind="stable")
        (line,) = axes.plot(
            sizes[order],
            tte_ms[order],
            marker="o",
            linestyle="none",
            label=f"{estimator} data",
        )
        xs = np.linspace(float(np.min(sizes)), float(np.max(sizes)), 100)
        predicted_ms = (fit.slope_ns_per_sample * xs + fit.intercept_ns) / 1_000_000
        suffix = ""
        if classifications and estimator in classifications:
            suffix = f", {classifications[estimator].complexity_class}"
        axes.plot(
            xs,
            predicted_ms,
            color=line.get_color(),
            label=f"{estimator} fit a={fit.slope_ns_per_sample:.4g} ns/N, R²={fit.r_squared:.4f}{suffix}",
        )
    axes.set_xlabel("Input size N (samples)")
    axes.set_ylabel("Time to execute (ms)")
    axes.set_title("Estimator complexity calibration")
    axes.legend()
    return figure, axes
