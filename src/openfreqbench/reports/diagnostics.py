"""Offline diagnostic plots from measured summary Parquet tables."""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from matplotlib import colormaps
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

_PARETO_KEYS = ("profile_id", "scenario_id", "hardware_id", "policy")
_PARETO_METRICS = ("fe_p95_hz", "avg_tte_ms")


@dataclass(frozen=True)
class ParetoDiagnostic:
    """Coordinates, frontier identifiers, and files for the Pareto diagnostic."""

    plot_path: Path
    data_csv: Path
    excluded_csv: Path
    frontier_by_group: dict[tuple[str, ...], tuple[str, ...]]
    status: str


@dataclass(frozen=True)
class DeadlineHeatmapDiagnostic:
    """Heatmap arrays and outputs for deadline miss-rate diagnostics."""

    plot_path: Path
    data_csv: Path
    excluded_csv: Path
    matrix_shapes: dict[tuple[str, ...], tuple[int, int]]
    normalization: tuple[float, float]
    title: str
    log_axes: bool
    status: str


@dataclass(frozen=True)
class QueueHistogramDiagnostic:
    """Per-scenario queue histogram counts and summary statistics."""

    plot_path: Path
    data_csv: Path
    excluded_csv: Path
    counts_by_group: dict[tuple[str, ...], tuple[int, ...]]
    mean_by_group: dict[tuple[str, ...], float]
    median_by_group: dict[tuple[str, ...], float]
    total_frames: int
    status: str


def _pareto_mask(
    x: np.ndarray[Any, Any],
    y: np.ndarray[Any, Any],
) -> np.ndarray[Any, Any]:
    keep = np.ones(x.size, dtype=bool)
    for i in range(x.size):
        if np.any((x <= x[i]) & (y <= y[i]) & ((x < x[i]) | (y < y[i]))):
            keep[i] = False
    return keep


def _coordinate_edges(
    values: list[float],
    *,
    logarithmic: bool,
) -> np.ndarray[Any, Any]:
    coordinates = np.asarray(values, dtype=np.float64)
    if coordinates.size == 1:
        value = float(coordinates[0])
        if logarithmic:
            return np.asarray([value / 1.5, value * 1.5], dtype=np.float64)
        return np.asarray([value - 0.5, value + 0.5], dtype=np.float64)
    if logarithmic:
        midpoints = np.sqrt(coordinates[:-1] * coordinates[1:])
        first = coordinates[0] ** 2 / midpoints[0]
        last = coordinates[-1] ** 2 / midpoints[-1]
    else:
        midpoints = (coordinates[:-1] + coordinates[1:]) / 2
        first = coordinates[0] - (midpoints[0] - coordinates[0])
        last = coordinates[-1] + (coordinates[-1] - midpoints[-1])
    return np.concatenate(([first], midpoints, [last]))


def _read_parquet(path: Path) -> list[dict[str, Any]]:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "Reading summary Parquet requires the optional 'pyarrow' dependency",
        ) from exc
    return cast(list[dict[str, Any]], pq.read_table(path).to_pylist())


def _read_metadata(path: Path) -> dict[str, str]:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "Reading summary Parquet requires the optional 'pyarrow' dependency",
        ) from exc
    raw = pq.read_schema(path).metadata or {}
    return {
        key.decode("utf-8", errors="replace"): value.decode("utf-8", errors="replace")
        for key, value in raw.items()
    }


def pareto_accuracy_latency(
    summary_parquet: Path,
    output_dir: Path,
) -> ParetoDiagnostic:
    """Plot FE@p95 [Hz] against mean TTE [ms] from a saved summary Parquet.

    Pareto fronts are computed on the original measured coordinates, separately
    for profile/scenario/hardware/policy. Unknown groups or metrics are excluded
    with a reason; no latency or accuracy value is inferred.
    """
    input_path = Path(summary_parquet)
    rows = _read_parquet(input_path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    plot_path = destination / "pareto_accuracy_latency.png"
    csv_path = destination / "pareto_accuracy_latency.csv"
    excluded_path = destination / "pareto_accuracy_latency_excluded.csv"

    if not rows:
        columns: set[str] = set()
    else:
        columns = set().union(*(row.keys() for row in rows))
    required = {"estimator_id", *_PARETO_KEYS, *_PARETO_METRICS}
    unavailable = sorted(required - columns)
    valid: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    if unavailable:
        excluded.append(
            {
                "estimator_id": "",
                "reason": f"Required columns unavailable: {', '.join(unavailable)}",
            },
        )
    else:
        for row in rows:
            identity_values = [row.get(key) for key in ("estimator_id", *_PARETO_KEYS)]
            if any(
                value is None or str(value).strip() == "" for value in identity_values
            ):
                excluded.append(
                    {
                        "estimator_id": str(row.get("estimator_id", "")),
                        "reason": "Missing estimator or comparability identity",
                    },
                )
                continue
            if row.get("status", "ok") != "ok":
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": f"Score status is {row['status']}",
                    },
                )
                continue
            try:
                x, y = float(row["fe_p95_hz"]), float(row["avg_tte_ms"])
            except (TypeError, ValueError):
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": "Accuracy or latency is missing",
                    },
                )
                continue
            if not np.isfinite(x) or not np.isfinite(y) or x < 0 or y < 0:
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": "Accuracy and latency must be finite and nonnegative",
                    },
                )
                continue
            valid.append({**row, "fe_p95_hz": x, "avg_tte_ms": y, "pareto": False})

    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in valid:
        group_key = tuple(str(row[column]) for column in _PARETO_KEYS)
        groups[group_key].append(row)
    frontier: dict[tuple[str, ...], tuple[str, ...]] = {}
    invalid_groups: set[tuple[str, ...]] = set()
    for group_key, group_rows in groups.items():
        estimator_ids = [str(row["estimator_id"]) for row in group_rows]
        if len(estimator_ids) != len(set(estimator_ids)):
            for row in group_rows:
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": "Duplicate estimator row within comparable group",
                    },
                )
            invalid_groups.add(group_key)
            continue
        mask = _pareto_mask(
            np.asarray([row["fe_p95_hz"] for row in group_rows], dtype=np.float64),
            np.asarray([row["avg_tte_ms"] for row in group_rows], dtype=np.float64),
        )
        ids = tuple(
            estimator
            for estimator, keep in zip(estimator_ids, mask, strict=True)
            if keep
        )
        frontier[group_key] = ids
        for row, keep in zip(group_rows, mask, strict=True):
            row["pareto"] = bool(keep)
    if invalid_groups:
        valid = [
            row
            for row in valid
            if tuple(str(row[key]) for key in _PARETO_KEYS) not in invalid_groups
        ]
        groups = {
            key: group for key, group in groups.items() if key not in invalid_groups
        }

    fields = (*_PARETO_KEYS, "estimator_id", "fe_p95_hz", "avg_tte_ms", "pareto")
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in sorted(
            valid,
            key=lambda item: tuple(
                str(item[key]) for key in (*_PARETO_KEYS, "estimator_id")
            ),
        ):
            writer.writerow({field: row[field] for field in fields})
    with excluded_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("estimator_id", "reason"),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(excluded)

    groups_items = list(sorted(groups.items()))
    n_axes = max(1, len(groups_items))
    n_cols = min(2, n_axes)
    n_rows = (n_axes + n_cols - 1) // n_cols
    figure = Figure(figsize=(6.2 * n_cols, 4.5 * n_rows), layout="constrained")
    FigureCanvasAgg(figure)
    axes = np.asarray(
        figure.subplots(n_rows, n_cols, squeeze=False),
        dtype=object,
    ).ravel()
    for axis_index, axis in enumerate(axes):
        if axis_index >= len(groups_items):
            axis.axis("off")
            continue
        key, group = groups_items[axis_index]
        for row in group:
            marker = "D" if row["pareto"] else "o"
            axis.scatter(row["avg_tte_ms"], row["fe_p95_hz"], marker=marker, s=42)
            axis.annotate(
                str(row["estimator_id"]),
                (row["avg_tte_ms"], row["fe_p95_hz"]),
                xytext=(4, 4),
                textcoords="offset points",
                fontsize=8,
            )
        axis.set_title(" · ".join(key), loc="left", fontsize=8)
        axis.set_xlabel("Mean TTE [ms]")
        axis.set_ylabel("FE at p95 [Hz]")
        axis.grid(True, alpha=0.2)
    if not groups_items:
        axes[0].text(
            0.5,
            0.5,
            "Comparable FE@p95 and TTE data unavailable",
            transform=axes[0].transAxes,
            ha="center",
            va="center",
        )
        axes[0].set_axis_off()
    try:
        figure.savefig(plot_path, dpi=180)
    finally:
        figure.clear()
    return ParetoDiagnostic(
        plot_path,
        csv_path,
        excluded_path,
        frontier,
        "ok" if groups_items else "unavailable",
    )


def deadline_miss_heatmap(
    summary_parquet: Path,
    output_dir: Path,
    *,
    log_axes: bool = False,
) -> DeadlineHeatmapDiagnostic:
    """Plot measured deadline-miss rates over explicit SNR x RoCoF cells.

    The color normalization is fixed to [0, 1] across runs. Duplicate cell
    rows and unknown identities are excluded rather than averaged implicitly.
    Logarithmic axes are available only when all represented coordinates are
    positive.
    """
    if type(log_axes) is not bool:
        raise ValueError("log_axes must be a boolean")
    input_path = Path(summary_parquet)
    rows = _read_parquet(input_path)
    source_metadata = _read_metadata(input_path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    plot_path = destination / "deadline_miss_heatmap.png"
    csv_path = destination / "deadline_miss_heatmap.csv"
    excluded_path = destination / "deadline_miss_heatmap_excluded.csv"

    suite = (
        source_metadata.get("experiment_id")
        or source_metadata.get("suite_id")
        or "suite metadata unavailable"
    )
    scenario_meta = source_metadata.get("scenario_id")
    title = f"Deadline miss rate · {suite}"
    if scenario_meta:
        title += f" · {scenario_meta}"
    required = {
        "estimator_id",
        "profile_id",
        "scenario_id",
        "hardware_id",
        "policy",
        "snr_db",
        "rocof_hz_per_s",
        "deadline_miss_rate",
    }
    columns = set().union(*(row.keys() for row in rows)) if rows else set()
    missing_columns = sorted(required - columns)
    excluded: list[dict[str, str]] = []
    valid: list[dict[str, Any]] = []
    if missing_columns:
        excluded.append(
            {
                "estimator_id": "",
                "reason": f"Required columns unavailable: {', '.join(missing_columns)}",
            },
        )
    else:
        for row in rows:
            identity = [
                row.get(key)
                for key in ("estimator_id", "profile_id", "hardware_id", "policy")
            ]
            if any(value is None or str(value).strip() == "" for value in identity):
                excluded.append(
                    {
                        "estimator_id": str(row.get("estimator_id", "")),
                        "reason": "Missing comparison identity",
                    },
                )
                continue
            if row.get("status", "ok") != "ok":
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": f"Score status is {row['status']}",
                    },
                )
                continue
            try:
                snr, rocof, rate = (
                    float(row[key])
                    for key in ("snr_db", "rocof_hz_per_s", "deadline_miss_rate")
                )
            except (TypeError, ValueError):
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": "SNR, RoCoF, or deadline miss rate is missing",
                    },
                )
                continue
            if (
                not np.isfinite(snr)
                or not np.isfinite(rocof)
                or not np.isfinite(rate)
                or not 0 <= rate <= 1
            ):
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": "Coordinates must be finite and miss rate must lie in [0, 1]",
                    },
                )
                continue
            valid.append(
                {
                    **row,
                    "snr_db": snr,
                    "rocof_hz_per_s": rocof,
                    "deadline_miss_rate": rate,
                },
            )

    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    group_keys = ("profile_id", "scenario_id", "estimator_id", "hardware_id", "policy")
    for row in valid:
        groups[tuple(str(row[key]) for key in group_keys)].append(row)
    matrices: dict[tuple[str, ...], np.ndarray[Any, Any]] = {}
    matrix_shapes: dict[tuple[str, ...], tuple[int, int]] = {}
    for group_key, group_rows in groups.items():
        cells: dict[tuple[float, float], list[dict[str, Any]]] = defaultdict(list)
        for row in group_rows:
            cells[(row["snr_db"], row["rocof_hz_per_s"])].append(row)
        if any(len(cell_rows) > 1 for cell_rows in cells.values()):
            for cell_rows in cells.values():
                if len(cell_rows) > 1:
                    for row in cell_rows:
                        excluded.append(
                            {
                                "estimator_id": str(row["estimator_id"]),
                                "reason": "Duplicate SNR x RoCoF cell",
                            },
                        )
            continue
        snr_values = sorted({coordinate[0] for coordinate in cells})
        rocof_values = sorted({coordinate[1] for coordinate in cells})
        if log_axes and (
            any(value <= 0 for value in snr_values)
            or any(value <= 0 for value in rocof_values)
        ):
            for row in group_rows:
                excluded.append(
                    {
                        "estimator_id": str(row["estimator_id"]),
                        "reason": "Log axes require positive SNR and RoCoF coordinates",
                    },
                )
            continue
        matrix = np.full((len(rocof_values), len(snr_values)), np.nan, dtype=np.float64)
        for (snr, rocof), cell_rows in cells.items():
            matrix[rocof_values.index(rocof), snr_values.index(snr)] = cell_rows[0][
                "deadline_miss_rate"
            ]
        matrices[group_key] = matrix
        matrix_shapes[group_key] = matrix.shape
        for row in group_rows:
            row["cell_status"] = "ok"

    for row in valid:
        row.setdefault("cell_status", "excluded")
    data_fields = (
        *group_keys,
        "scenario_id",
        "snr_db",
        "rocof_hz_per_s",
        "deadline_miss_rate",
        "cell_status",
    )
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=data_fields, lineterminator="\n")
        writer.writeheader()
        for row in sorted(
            valid,
            key=lambda item: tuple(
                str(item.get(key, ""))
                for key in (*group_keys, "scenario_id", "snr_db", "rocof_hz_per_s")
            ),
        ):
            writer.writerow({field: row.get(field, "") for field in data_fields})
    with excluded_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("estimator_id", "reason"),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(excluded)

    group_items = list(sorted(matrices.items()))
    n_axes = max(1, len(group_items))
    n_cols = min(2, n_axes)
    n_rows = (n_axes + n_cols - 1) // n_cols
    figure = Figure(figsize=(6.2 * n_cols, 4.7 * n_rows), layout="constrained")
    FigureCanvasAgg(figure)
    axes = np.asarray(
        figure.subplots(n_rows, n_cols, squeeze=False),
        dtype=object,
    ).ravel()
    image = None
    for axis_index, axis in enumerate(axes):
        if axis_index >= len(group_items):
            axis.axis("off")
            continue
        group_key, matrix = group_items[axis_index]
        group_rows = groups[group_key]
        snr_values = sorted({row["snr_db"] for row in group_rows})
        rocof_values = sorted({row["rocof_hz_per_s"] for row in group_rows})
        image = axis.pcolormesh(
            _coordinate_edges(snr_values, logarithmic=log_axes),
            _coordinate_edges(rocof_values, logarithmic=log_axes),
            matrix,
            shading="flat",
            vmin=0.0,
            vmax=1.0,
            cmap="viridis",
        )
        axis.set_xticks(snr_values, labels=[str(value) for value in snr_values])
        axis.set_yticks(rocof_values, labels=[str(value) for value in rocof_values])
        axis.set_title(" · ".join(group_key), loc="left", fontsize=8)
        axis.set_xlabel("SNR [dB]")
        axis.set_ylabel("RoCoF [Hz/s]")
        if log_axes:
            axis.set_xscale("log")
            axis.set_yscale("log")
    if image is not None:
        figure.colorbar(
            image,
            ax=list(axes[: len(group_items)]),
            label="Deadline miss rate",
            shrink=0.9,
        )
    else:
        axes[0].text(
            0.5,
            0.5,
            "Comparable SNR, RoCoF, and deadline data unavailable",
            transform=axes[0].transAxes,
            ha="center",
            va="center",
        )
        axes[0].set_axis_off()
    figure.suptitle(title)
    try:
        figure.savefig(plot_path, dpi=180)
    finally:
        figure.clear()
    return DeadlineHeatmapDiagnostic(
        plot_path,
        csv_path,
        excluded_path,
        matrix_shapes,
        (0.0, 1.0),
        title,
        log_axes,
        "ok" if matrices else "unavailable",
    )


def queue_length_histogram(
    summary_parquet: Path,
    output_dir: Path,
) -> QueueHistogramDiagnostic:
    """Plot fixed-bin queue-length distributions and annotate mean/median.

    Queue lengths are treated as measured nonnegative integer frame values.
    Bins 0 through 64 are fixed; values above 64 share an explicit overflow
    bin. Profiles, estimators, hardware, and policies are never merged.
    """
    rows = _read_parquet(Path(summary_parquet))
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    plot_path = destination / "queue_length_histogram.png"
    csv_path = destination / "queue_length_histogram.csv"
    excluded_path = destination / "queue_length_histogram_excluded.csv"
    required = {"scenario_id", "hardware_id", "policy", "queue_len"}
    columns = set().union(*(row.keys() for row in rows)) if rows else set()
    missing = sorted(required - columns)
    excluded: list[dict[str, str]] = []
    grouped: dict[tuple[str, ...], list[int]] = defaultdict(list)
    group_columns = tuple(
        column
        for column in (
            "profile_id",
            "scenario_id",
            "estimator_id",
            "hardware_id",
            "policy",
        )
        if column in columns
    )
    if missing:
        excluded.append(
            {
                "scenario_id": "",
                "reason": f"Required columns unavailable: {', '.join(missing)}",
            },
        )
    else:
        for row in rows:
            if row.get("status", "ok") != "ok":
                excluded.append(
                    {
                        "scenario_id": str(row.get("scenario_id", "")),
                        "reason": f"Frame status is {row['status']}",
                    },
                )
                continue
            identity_values = [row.get(column) for column in group_columns]
            if any(
                value is None or str(value).strip() == "" for value in identity_values
            ):
                excluded.append(
                    {
                        "scenario_id": str(row.get("scenario_id", "")),
                        "reason": "Missing scenario or comparability identity",
                    },
                )
                continue
            try:
                raw_queue = float(row["queue_len"])
            except (TypeError, ValueError):
                excluded.append(
                    {
                        "scenario_id": str(row.get("scenario_id", "")),
                        "reason": "queue_len is missing or nonnumeric",
                    },
                )
                continue
            if (
                not np.isfinite(raw_queue)
                or raw_queue < 0
                or not raw_queue.is_integer()
            ):
                excluded.append(
                    {
                        "scenario_id": str(row.get("scenario_id", "")),
                        "reason": "queue_len must be a finite nonnegative integer",
                    },
                )
                continue
            grouped[tuple(str(value) for value in identity_values)].append(
                int(raw_queue),
            )

    counts_by_group: dict[tuple[str, ...], tuple[int, ...]] = {}
    mean_by_group: dict[tuple[str, ...], float] = {}
    median_by_group: dict[tuple[str, ...], float] = {}
    for group, values in grouped.items():
        base_counts = np.bincount([min(value, 65) for value in values], minlength=66)
        counts_by_group[group] = tuple(int(count) for count in base_counts)
        mean_by_group[group] = float(np.mean(values))
        median_by_group[group] = float(np.median(values))

    csv_fields = (*group_columns, "bin", "count", "total_frames", "mean", "median")
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=csv_fields, lineterminator="\n")
        writer.writeheader()
        for group in sorted(counts_by_group):
            identity_map: dict[str, str] = dict(zip(group_columns, group, strict=True))
            group_counts = counts_by_group[group]
            for index, count in enumerate(group_counts):
                writer.writerow(
                    {
                        **identity_map,
                        "bin": ">64" if index == 65 else index,
                        "count": count,
                        "total_frames": len(grouped[group]),
                        "mean": mean_by_group[group],
                        "median": median_by_group[group],
                    },
                )
    with excluded_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("scenario_id", "reason"),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(excluded)

    group_items = list(sorted(counts_by_group.items()))
    figure = Figure(
        figsize=(7.5, max(3.5, 3.0 * len(group_items))),
        layout="constrained",
    )
    FigureCanvasAgg(figure)
    if group_items:
        axes = figure.subplots(len(group_items), 1, squeeze=False).ravel()
        palette = colormaps["tab20"]
        for index, axis in enumerate(axes):
            group, counts_tuple = group_items[index]
            bin_counts = np.asarray(counts_tuple, dtype=np.int64)
            x = np.arange(66)
            color = palette(index % 20)
            axis.bar(x, bin_counts, width=0.9, color=color, alpha=0.85)
            axis.axvline(
                mean_by_group[group],
                color="#202020",
                linestyle="--",
                linewidth=1.2,
                label=f"Mean {mean_by_group[group]:.3g}",
            )
            axis.axvline(
                median_by_group[group],
                color="#9d2525",
                linestyle=":",
                linewidth=1.4,
                label=f"Median {median_by_group[group]:.3g}",
            )
            axis.set_title(" · ".join(group), loc="left", fontsize=8)
            axis.set_xlabel("Queue length per frame (0-64; overflow >64)")
            axis.set_ylabel("Frame count")
            axis.set_xlim(
                -0.8,
                max(65.8, mean_by_group[group] + 0.5, median_by_group[group] + 0.5),
            )
            axis.set_xticks(
                [*range(0, 65, 8), 65],
                labels=[*[str(value) for value in range(0, 65, 8)], ">64"],
            )
            axis.grid(axis="y", alpha=0.2)
            axis.legend(fontsize=7)
    else:
        axis = figure.subplots()
        axis.text(
            0.5,
            0.5,
            "Queue length unavailable in saved summary",
            transform=axis.transAxes,
            ha="center",
            va="center",
        )
        axis.set_axis_off()
    figure.suptitle("Queue length distribution by scenario and compatible run")
    try:
        figure.savefig(plot_path, dpi=180)
    finally:
        figure.clear()
    return QueueHistogramDiagnostic(
        plot_path,
        csv_path,
        excluded_path,
        counts_by_group,
        mean_by_group,
        median_by_group,
        sum(len(values) for values in grouped.values()),
        "ok" if grouped else "unavailable",
    )
