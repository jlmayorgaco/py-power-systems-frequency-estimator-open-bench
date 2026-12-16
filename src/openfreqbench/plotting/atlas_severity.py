"""Severity maps and provenance-compatible accuracy/cost Pareto frontiers."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from openfreqbench.application.atlas import AtlasResult
from openfreqbench.profiling.phases import ProfileReport


@dataclass(frozen=True)
class SeverityCell:
    signed_severity: float
    value_hz: float | None
    observed: int
    planned: int
    missing: bool


@dataclass(frozen=True)
class SeverityMap:
    parameter: str
    severity_unit: str
    method_id: str
    window_key: str
    severity_values: tuple[float, ...]
    cells: tuple[SeverityCell, ...]
    metric_unit: str = "Hz"


@dataclass(frozen=True)
class CostMeasurement:
    method_id: str
    cpu_seconds: float
    device_id: str
    conditions_sha256: str
    repetitions: int
    phase: str = "processing"
    status: str = "ok"
    source: str = "phase-profile"


@dataclass(frozen=True)
class ParetoCandidate:
    method_id: str
    accuracy: float
    accuracy_metric: str
    accuracy_unit: str
    cost: CostMeasurement


@dataclass(frozen=True)
class ParetoResult:
    device_id: str
    conditions_sha256: str
    frontier: tuple[ParetoCandidate, ...]
    dominated: tuple[str, ...]
    excluded: tuple[tuple[str, str], ...]


def build_severity_map(
    result: AtlasResult,
    method_id: str,
    window_key: str,
) -> SeverityMap:
    """Aggregate already-scored ATLAS cases without filling absent cells."""
    if method_id not in result.methods:
        raise ValueError(f"Unknown ATLAS method: {method_id}")
    planned = tuple(
        sorted(
            {
                magnitude * sign
                for magnitude in result.design.magnitudes
                for sign in result.design.signs
            },
        ),
    )
    values: dict[float, list[float]] = defaultdict(list)
    observed: dict[float, int] = defaultdict(int)
    for item in result.cases:
        severity = item.signed_severity
        observed[severity] += 1
        prediction = next(
            (p for p in item.trial.predictions if p.method_id == method_id),
            None,
        )
        if prediction is None:
            continue
        score = next((s for s in prediction.scores if s.key == window_key), None)
        if score is None:
            continue
        if (
            score.status == "ok"
            and score.rmse_hz is not None
            and math.isfinite(score.rmse_hz)
        ):
            values[severity].append(float(score.rmse_hz))
    planned_per_point = len(result.design.test_seeds)
    cells = tuple(
        SeverityCell(
            severity,
            float(np.mean(values[severity])) if values[severity] else None,
            observed[severity],
            planned_per_point,
            not bool(values[severity]),
        )
        for severity in planned
    )
    return SeverityMap(
        result.design.parameter,
        result.design.unit,
        method_id,
        window_key,
        planned,
        cells,
    )


def draw_severity_map(severity_map: SeverityMap, *, ax: Any = None) -> tuple[Any, Any]:
    """Render a one-row heatmap; missing combinations are gray and labeled."""
    import matplotlib.pyplot as plt

    if ax is None:
        figure, ax = plt.subplots(figsize=(max(4, len(severity_map.cells) * 0.7), 2.8))
    else:
        figure = ax.figure
    values = np.asarray(
        [
            [
                np.nan if cell.value_hz is None else cell.value_hz
                for cell in severity_map.cells
            ],
        ],
        dtype=float,
    )
    palette = plt.get_cmap("viridis").with_extremes(bad="#b7b7b7")
    image = ax.imshow(values, aspect="auto", cmap=palette)
    ax.set_xticks(range(len(severity_map.cells)))
    ax.set_xticklabels([f"{cell.signed_severity:g}" for cell in severity_map.cells])
    ax.set_yticks([0], [severity_map.method_id])
    ax.set_xlabel(f"{severity_map.parameter} ({severity_map.severity_unit})")
    ax.set_title(f"{severity_map.window_key} error; gray = missing")
    colorbar = figure.colorbar(image, ax=ax)
    colorbar.set_label(f"Mean error ({severity_map.metric_unit})")
    for index, cell in enumerate(severity_map.cells):
        if cell.missing:
            ax.text(
                index,
                0,
                f"missing\n{cell.observed}/{cell.planned}",
                ha="center",
                va="center",
            )
    return figure, ax


def cost_from_profile(
    method_id: str,
    report: ProfileReport,
    *,
    device_id: str,
    conditions_sha256: str,
) -> CostMeasurement:
    """Extract processing CPU median from a measured profile report."""
    if not device_id.strip() or len(conditions_sha256) != 64:
        raise ValueError(
            "Cost requires device identity and measurement conditions hash",
        )
    try:
        int(conditions_sha256, 16)
    except ValueError as exc:
        raise ValueError("conditions_sha256 must be hexadecimal") from exc
    summary = next((row for row in report.summary if row.phase == "processing"), None)
    if (
        summary is None
        or summary.cpu_median_seconds is None
        or summary.completed < 1
        or report.repetitions < 1
    ):
        raise ValueError("Profile has no successful processing CPU measurement")
    return CostMeasurement(
        method_id,
        summary.cpu_median_seconds,
        device_id,
        conditions_sha256,
        summary.completed,
    )


def build_pareto_frontier(
    candidates: tuple[ParetoCandidate, ...],
    *,
    device_id: str | None = None,
    conditions_sha256: str | None = None,
) -> ParetoResult:
    """Use only measured compatible costs; lower accuracy error and CPU seconds win."""
    if not candidates:
        raise ValueError("No Pareto candidates supplied")
    all_devices = {item.cost.device_id for item in candidates}
    if device_id is None and len(all_devices) != 1:
        raise ValueError("Cannot build a joint frontier across different devices")
    selected_device = device_id or next(iter(all_devices))
    all_conditions = {item.cost.conditions_sha256 for item in candidates}
    if conditions_sha256 is None and len(all_conditions) != 1:
        raise ValueError(
            "Cannot build a joint frontier across different measurement conditions",
        )
    selected_conditions = conditions_sha256 or next(iter(all_conditions))
    eligible = []
    excluded = []
    for item in candidates:
        cost = item.cost
        reason = None
        if cost.device_id != selected_device:
            reason = "incompatible_device"
        elif cost.conditions_sha256 != selected_conditions:
            reason = "incompatible_measurement_conditions"
        elif cost.phase != "processing" or cost.source != "phase-profile":
            reason = "cost_not_from_processing_profile"
        elif cost.status != "ok":
            reason = "cost_measurement_failed"
        elif (
            cost.repetitions < 1
            or not math.isfinite(cost.cpu_seconds)
            or cost.cpu_seconds <= 0
        ):
            reason = "invalid_measured_cost"
        elif (
            not item.method_id.strip()
            or not item.accuracy_metric
            or not item.accuracy_unit
        ):
            reason = "missing_accuracy_provenance"
        elif not math.isfinite(item.accuracy) or item.accuracy < 0:
            reason = "invalid_accuracy"
        if reason:
            excluded.append((item.method_id, reason))
        else:
            eligible.append(item)
    if not eligible:
        raise ValueError("No compatible measured costs remain for a Pareto frontier")
    accuracy_provenance = {
        (item.accuracy_metric, item.accuracy_unit) for item in eligible
    }
    if len(accuracy_provenance) != 1:
        raise ValueError("Accuracy metrics or units differ across Pareto candidates")
    frontier = []
    dominated = []
    for point in eligible:
        is_dominated = any(
            other is not point
            and other.accuracy <= point.accuracy
            and other.cost.cpu_seconds <= point.cost.cpu_seconds
            and (
                other.accuracy < point.accuracy
                or other.cost.cpu_seconds < point.cost.cpu_seconds
            )
            for other in eligible
        )
        if is_dominated:
            dominated.append(point.method_id)
        else:
            frontier.append(point)
    frontier.sort(
        key=lambda point: (point.accuracy, point.cost.cpu_seconds, point.method_id),
    )
    return ParetoResult(
        selected_device,
        selected_conditions,
        tuple(frontier),
        tuple(sorted(dominated)),
        tuple(excluded),
    )


def draw_pareto_frontier(result: ParetoResult) -> tuple[Any, Any]:
    """Plot nondominated points with accuracy units and hardware identity visible."""
    import matplotlib.pyplot as plt

    if not result.frontier:
        raise ValueError("Pareto result has no frontier points")
    figure, ax = plt.subplots(figsize=(5.5, 3.6))
    first = result.frontier[0]
    for point in result.frontier:
        ax.scatter(point.accuracy, point.cost.cpu_seconds, label=point.method_id)
        ax.annotate(
            point.method_id,
            (point.accuracy, point.cost.cpu_seconds),
            xytext=(4, 4),
            textcoords="offset points",
        )
    ax.set_xlabel(f"{first.accuracy_metric} ({first.accuracy_unit})")
    ax.set_ylabel("Processing CPU time (s)")
    ax.set_title(
        f"Pareto frontier · device {result.device_id} · conditions {result.conditions_sha256[:12]}",
    )
    ax.grid(True)
    return figure, ax
