"""Monte Carlo temporal bands and seed-paired score differences."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from numpy.typing import NDArray

FloatVector = NDArray[np.float64]
BoolVector = NDArray[np.bool_]


@dataclass(frozen=True)
class MCTemporalBand:
    """Per-sample P10/P50/P90 values with the count of contributing runs."""

    time_s: FloatVector
    p10: FloatVector
    p50: FloatVector
    p90: FloatVector
    valid_count: NDArray[np.int64]
    n_planned: int

    def __post_init__(self) -> None:
        arrays = {
            name: np.asarray(getattr(self, name), dtype=np.float64).copy()
            for name in ("time_s", "p10", "p50", "p90")
        }
        raw_counts = np.asarray(self.valid_count)
        if raw_counts.dtype.kind not in "iu":
            raise ValueError("valid_count must contain integers")
        if type(self.n_planned) is not int or self.n_planned < 1:
            raise ValueError("n_planned must be a positive integer")
        counts = raw_counts.astype(np.int64, copy=True)
        size = arrays["time_s"].size
        if size < 2 or any(array.shape != (size,) for array in arrays.values()):
            raise ValueError(
                "Time and percentile arrays must be matching vectors with at least two points",
            )
        if not np.isfinite(arrays["time_s"]).all() or np.any(
            np.diff(arrays["time_s"]) <= 0,
        ):
            raise ValueError("time_s must be finite and strictly increasing")
        if (
            counts.shape != (size,)
            or np.any(counts < 0)
            or np.any(counts > self.n_planned)
        ):
            raise ValueError(
                "valid_count must match time and stay within the planned run count",
            )
        available = counts > 0
        quantiles = np.vstack((arrays["p10"], arrays["p50"], arrays["p90"]))
        if not np.isfinite(quantiles[:, available]).all():
            raise ValueError("Available sample counts require finite P10, P50, and P90")
        if np.any(quantiles[0, available] > quantiles[1, available]) or np.any(
            quantiles[1, available] > quantiles[2, available],
        ):
            raise ValueError("Percentiles must satisfy P10 <= P50 <= P90")
        if np.isfinite(quantiles[:, ~available]).any():
            raise ValueError(
                "Percentiles must be missing where no valid runs contribute",
            )
        for name, array in arrays.items():
            array.setflags(write=False)
            object.__setattr__(self, name, array)
        counts.setflags(write=False)
        object.__setattr__(self, "valid_count", counts)


@dataclass(frozen=True)
class MCPairedDifference:
    """Differences in the caller's seed order, retaining excluded seed identities."""

    seeds: tuple[int, ...]
    difference_hz: FloatVector
    valid: BoolVector

    def __post_init__(self) -> None:
        seeds = tuple(self.seeds)
        differences = np.asarray(self.difference_hz, dtype=np.float64).copy()
        raw_valid = np.asarray(self.valid)
        if raw_valid.dtype.kind != "b":
            raise ValueError("Paired validity must be boolean")
        valid = raw_valid.copy()
        if not seeds or any(type(seed) is not int or seed < 0 for seed in seeds):
            raise ValueError(
                "Expected a nonempty sequence of nonnegative integer seeds",
            )
        if len(set(seeds)) != len(seeds):
            raise ValueError("Paired seeds must be distinct")
        if differences.shape != (len(seeds),) or valid.shape != differences.shape:
            raise ValueError(
                "Paired differences and validity must match the seed sequence",
            )
        if not np.isfinite(differences[valid]).all():
            raise ValueError("Valid paired differences must be finite")
        differences[~valid] = np.nan
        differences.setflags(write=False)
        valid.setflags(write=False)
        object.__setattr__(self, "seeds", seeds)
        object.__setattr__(self, "difference_hz", differences)
        object.__setattr__(self, "valid", valid)

    @property
    def excluded_seeds(self) -> tuple[int, ...]:
        """Return invalid seed IDs in their original planned order."""
        return tuple(
            seed
            for seed, valid in zip(self.seeds, self.valid, strict=True)
            if not valid
        )


def finite_percentiles(
    matrix: NDArray[np.float64],
    percentiles: tuple[int, ...],
) -> NDArray[np.float64]:
    """Summarize the available runs per sample, leaving unsupported columns blank."""
    finite = np.isfinite(matrix)
    supported = np.any(finite, axis=0)
    result = np.full((len(percentiles), matrix.shape[1]), np.nan, dtype=np.float64)
    if np.any(supported):
        values = np.where(finite[:, supported], matrix[:, supported], np.nan)
        result[:, supported] = np.nanpercentile(values, percentiles, axis=0)
    return result


def summarize_temporal_band(
    time_s: Sequence[float] | FloatVector,
    values_by_seed: Mapping[int, Sequence[float] | FloatVector],
    valid_by_seed: Mapping[int, Sequence[bool] | BoolVector],
) -> MCTemporalBand:
    """Compute per-sample P10/P50/P90 and valid counts without filling missing data."""
    time = np.asarray(time_s, dtype=np.float64)
    if (
        time.ndim != 1
        or time.size < 2
        or not np.isfinite(time).all()
        or np.any(np.diff(time) <= 0)
    ):
        raise ValueError("time_s must be a finite, strictly increasing vector")
    seeds = tuple(values_by_seed)
    if not seeds or set(seeds) != set(valid_by_seed):
        raise ValueError(
            "Value and validity mappings must contain the same nonempty seed set",
        )
    matrix = np.full((len(seeds), time.size), np.nan, dtype=np.float64)
    for row, seed in enumerate(seeds):
        values = np.asarray(values_by_seed[seed], dtype=np.float64)
        valid = np.asarray(valid_by_seed[seed])
        if (
            values.shape != time.shape
            or valid.shape != time.shape
            or valid.dtype.kind != "b"
        ):
            raise ValueError(
                "Each run must provide matching values and boolean validity on the time grid",
            )
        good = valid & np.isfinite(values)
        matrix[row, good] = values[good]
    counts = np.count_nonzero(np.isfinite(matrix), axis=0).astype(np.int64)
    quantiles = finite_percentiles(matrix, (10, 50, 90))
    return MCTemporalBand(
        time,
        quantiles[0],
        quantiles[1],
        quantiles[2],
        counts,
        len(seeds),
    )


def _build_figure(
    band: MCTemporalBand,
    paired: MCPairedDifference,
    *,
    method_label: str,
    difference_label: str,
    window_label: str,
) -> Figure:
    figure = Figure(
        figsize=(11.5, 8.3),
        layout="constrained",
    )
    FigureCanvasAgg(figure)
    band_axis, pair_axis = figure.subplots(
        2,
        1,
        gridspec_kw={"height_ratios": (1.2, 1.0)},
    )
    available = band.valid_count > 0
    if available.any():
        band_axis.fill_between(
            band.time_s,
            band.p10,
            band.p90,
            where=available,
            color="#8db6d8",
            alpha=0.36,
            label="P10-P90 (valid runs)",
        )
        band_axis.plot(
            band.time_s,
            np.where(available, band.p50, np.nan),
            color="#155b86",
            linewidth=1.6,
            label="P50",
        )
    else:
        band_axis.text(
            0.5,
            0.52,
            "No valid temporal samples; percentile band omitted.",
            transform=band_axis.transAxes,
            ha="center",
            va="center",
            color="#555555",
            fontsize=10,
        )
    band_axis.set_title(
        f"Temporal error distribution · {method_label}",
        loc="left",
        fontweight="bold",
    )
    band_axis.set_ylabel("Frequency error [Hz]")
    band_axis.set_xlabel("Time [s]")
    band_axis.grid(axis="y", color="#d9e0e5", linewidth=0.7)
    band_axis.spines[["top", "right"]].set_visible(False)
    if available.any():
        band_axis.legend(loc="upper left", frameon=False, fontsize=8)

    count_axis = band_axis.twinx()
    count_axis.step(
        band.time_s,
        band.valid_count,
        where="mid",
        color="#68757e",
        linewidth=1.0,
        alpha=0.8,
        label="Valid runs per sample",
    )
    count_axis.set_ylim(0, max(1, band.n_planned) * 1.12)
    count_axis.set_ylabel(f"Valid realizations [n / {band.n_planned}]", color="#59656e")
    count_axis.tick_params(axis="y", colors="#59656e")
    count_axis.spines["top"].set_visible(False)
    band_axis.text(
        0.99,
        0.96,
        "Band uses only valid finite estimates at each time point.",
        transform=band_axis.transAxes,
        ha="right",
        va="top",
        fontsize=7.5,
        color="#4e5961",
    )

    positions = np.arange(len(paired.seeds))
    valid_positions = positions[paired.valid]
    excluded_positions = positions[~paired.valid]
    valid_values = paired.difference_hz[paired.valid]
    pair_count = int(paired.valid.sum())
    if pair_count:
        pair_axis.scatter(
            valid_positions,
            valid_values,
            color="#155b86",
            s=24,
            zorder=3,
            label="Valid shared-seed pair",
        )
        magnitude = max(float(np.max(np.abs(valid_values))), 0.05)
        margin = max(magnitude * 0.18, 0.03)
        excluded_y = -magnitude - margin * 0.55
        pair_axis.set_ylim(excluded_y - margin * 0.7, magnitude + margin)
    else:
        magnitude = 1.0
        margin = 0.2
        excluded_y = -0.78
        pair_axis.set_ylim(-1.05, 1.0)
        pair_axis.text(
            0.5,
            0.94,
            f"No valid paired differences (0 of {len(paired.seeds)}); no score band shown.",
            transform=pair_axis.transAxes,
            ha="center",
            va="top",
            fontsize=9,
            color="#9b2d30",
        )
    if excluded_positions.size:
        pair_axis.scatter(
            excluded_positions,
            np.full(excluded_positions.shape, excluded_y),
            marker="x",
            color="#b23a48",
            s=32,
            linewidth=1.2,
            zorder=4,
            label="Excluded: invalid/missing pair",
        )
    pair_axis.axhline(0.0, color="#59656e", linewidth=0.9, linestyle="--", zorder=1)
    pair_axis.set_xlim(-0.6, len(paired.seeds) - 0.4)
    stride = max(1, (len(positions) + 31) // 32)
    pair_axis.set_xticks(positions[::stride])
    pair_axis.set_xticklabels(
        [str(seed) for seed in paired.seeds[::stride]],
        rotation=90,
        fontsize=6,
    )
    pair_axis.set_xlabel("Seed (input order)")
    pair_axis.set_ylabel("Paired RMSE difference [Hz]")
    pair_axis.set_title(
        f"{difference_label} · {window_label} · {pair_count}/{len(paired.seeds)} valid pairs",
        loc="left",
        fontweight="bold",
    )
    pair_axis.grid(axis="y", color="#d9e0e5", linewidth=0.7)
    pair_axis.spines[["top", "right"]].set_visible(False)
    if pair_count or excluded_positions.size:
        pair_axis.legend(loc="lower right", frameon=True, fontsize=8)
    return figure


def plot_mc_bands(
    band: MCTemporalBand,
    paired: MCPairedDifference,
    out_path: Path,
    *,
    method_label: str = "EKF_Freq",
    difference_label: str = "EKF_Freq - ZeroCrossing",
    window_label: str = "100 ms",
) -> Path:
    """Save temporal P10/P50/P90 bands and paired score differences by seed."""
    if not isinstance(band, MCTemporalBand) or not isinstance(
        paired,
        MCPairedDifference,
    ):
        raise TypeError("Expected MCTemporalBand and MCPairedDifference inputs")
    if (
        not method_label.strip()
        or not difference_label.strip()
        or not window_label.strip()
    ):
        raise ValueError("Plot labels must be nonempty strings")
    figure = _build_figure(
        band,
        paired,
        method_label=method_label,
        difference_label=difference_label,
        window_label=window_label,
    )
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        figure.savefig(output, dpi=220, bbox_inches="tight")
    finally:
        figure.clear()
    return output
