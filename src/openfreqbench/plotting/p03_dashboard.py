"""Compose P03 Figure 2 from saved temporal and aggregate observations."""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np

from openfreqbench.plotting.p03_tracking import (
    TrackingPanel,
    TrackingTrace,
    aggregate_tracking_panel,
)

_POSITIONS = ("00", "01", "10", "11", "20", "21", "30", "31")


@dataclass(frozen=True)
class DashboardObservation:
    """One run-level result or compatible aggregate observation from a saved report."""

    profile_id: str
    scenario: str
    family: str
    method: str
    seed: int
    rmse_hz: float | None
    mae_hz: float | None
    trip_risk_s: float | None
    cpu_us_per_sample: float | None
    hardware_id: str
    policy: str
    source_sha256: str = ""

    def __post_init__(self) -> None:
        if not all(
            (
                self.profile_id,
                self.scenario,
                self.family,
                self.method,
                self.hardware_id,
                self.policy,
            ),
        ):
            raise ValueError(
                "Profile, scenario, family, method, hardware, and policy are required",
            )
        if type(self.seed) is not int or self.seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        for name in ("rmse_hz", "mae_hz", "trip_risk_s", "cpu_us_per_sample"):
            value = getattr(self, name)
            if value is not None and (not np.isfinite(value) or value < 0):
                raise ValueError(f"{name} must be finite and nonnegative or None")


@dataclass(frozen=True)
class P03Dashboard:
    """Eight panel datasets, exclusions, profile identity, and rendered outputs."""

    profile_id: str
    panel_rows: dict[str, tuple[dict[str, Any], ...]]
    exclusions: tuple[dict[str, str], ...]
    svg_path: Path
    panel_csv: Path
    exclusions_csv: Path
    metadata_json: Path


def pareto_mask(
    x: np.ndarray[Any, Any],
    y: np.ndarray[Any, Any],
) -> np.ndarray[Any, Any]:
    """Return nondominated points for minimization, using original unmodified values."""
    x_values = np.asarray(x, dtype=float)
    y_values = np.asarray(y, dtype=float)
    if x_values.ndim != 1 or y_values.shape != x_values.shape:
        raise ValueError("Pareto coordinates must be matching vectors")
    if not np.isfinite(x_values).all() or not np.isfinite(y_values).all():
        raise ValueError("Pareto coordinates must be finite")
    keep = np.ones(x_values.size, dtype=bool)
    for index in range(x_values.size):
        dominates = (x_values <= x_values[index]) & (y_values <= y_values[index])
        strict = (x_values < x_values[index]) | (y_values < y_values[index])
        if np.any(dominates & strict):
            keep[index] = False
    return keep


def _distribution_rows(
    observations: tuple[DashboardObservation, ...],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    panel: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    for row in observations:
        if row.method == "LKF2":
            excluded.append(
                {
                    "panel_id": "20",
                    "method": row.method,
                    "reason": "historical P03 panel 20 filter",
                },
            )
        elif row.rmse_hz is not None:
            panel.append(
                {
                    "profile_id": row.profile_id,
                    "scenario": row.scenario,
                    "family": row.family,
                    "method": row.method,
                    "seed": row.seed,
                    "rmse_hz": row.rmse_hz,
                    "hardware_id": row.hardware_id,
                    "policy": row.policy,
                    "source_sha256": row.source_sha256,
                },
            )
    return panel, excluded


def _cost_rows(
    observations: tuple[DashboardObservation, ...],
    *,
    metric: str,
    panel_id: str,
    display_floor: float | None = None,
    value_scale: float = 1.0,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    grouped: dict[tuple[str, str, str, str], list[DashboardObservation]] = defaultdict(
        list,
    )
    excluded: list[dict[str, str]] = []
    panel: list[dict[str, Any]] = []
    for observation in observations:
        value = getattr(observation, metric)
        if value is None:
            continue
        grouped[
            (
                observation.profile_id,
                observation.hardware_id,
                observation.policy,
                observation.method,
            )
        ].append(observation)
    for (profile, hardware, policy, method), records in grouped.items():
        values = np.asarray(
            [
                float(getattr(observation, metric)) * value_scale
                for observation in records
            ],
            dtype=np.float64,
        )
        cpu_values = np.asarray(
            [
                observation.cpu_us_per_sample
                for observation in records
                if observation.cpu_us_per_sample is not None
            ],
            dtype=np.float64,
        )
        if metric != "cpu_us_per_sample" and (cpu_values.size != values.size):
            excluded.append(
                {
                    "panel_id": panel_id,
                    "method": method,
                    "reason": "CPU measurement unavailable",
                },
            )
            continue
        if metric == "cpu_us_per_sample":
            cpu_mean = float(np.mean(values))
            other_metric = ""
            other_mean = float("nan")
        else:
            cpu_mean = float(np.mean(cpu_values))
            other_metric = metric
            other_mean = float(np.mean(values))
        if not np.isfinite(cpu_mean) or (other_metric and not np.isfinite(other_mean)):
            continue
        cost_row: dict[str, Any] = {
            "panel_id": panel_id,
            "profile_id": profile,
            "scenario": ";".join(
                sorted({observation.scenario for observation in records}),
            ),
            "method": method,
            "family": records[0].family,
            "hardware_id": hardware,
            "policy": policy,
            "n": len(records),
            "cpu_us_per_sample": cpu_mean,
            "metric": other_metric,
            "metric_mean": other_mean if other_metric else "",
            "pareto": False,
        }
        if display_floor is not None and other_metric == "trip_risk_s":
            cost_row["metric_display"] = max(other_mean, display_floor)
        else:
            cost_row["metric_display"] = other_mean if other_metric else ""
        panel.append(cost_row)

    compat: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for cost_record in panel:
        compat[
            (
                cost_record["profile_id"],
                cost_record["scenario"],
                cost_record["hardware_id"],
                cost_record["policy"],
            )
        ].append(cost_record)
    for group in compat.values():
        valid_rows = [row for row in group if row["metric"]]
        if not valid_rows:
            continue
        mask = pareto_mask(
            np.asarray([row["cpu_us_per_sample"] for row in valid_rows]),
            np.asarray([row["metric_mean"] for row in valid_rows]),
        )
        for cost_record, is_pareto in zip(valid_rows, mask, strict=True):
            cost_record["pareto"] = bool(is_pareto)
    return panel, excluded


def _draw_dashboard(
    panel_rows: dict[str, tuple[dict[str, Any], ...]],
    temporal: tuple[TrackingPanel, ...],
) -> Figure:
    fig = Figure(figsize=(14, 12), layout="constrained")
    FigureCanvasAgg(fig)
    axes = fig.subplots(4, 2, squeeze=False)
    temporal_positions = {
        "00": (0, 0),
        "01": (0, 1),
        "10": (1, 0),
        "11": (1, 1),
        "21": (2, 1),
    }
    for panel in temporal:
        axis = axes[temporal_positions[panel.spec.panel_id]]
        if panel.status == "no_records":
            axis.text(
                0.5,
                0.5,
                "No saved traces",
                transform=axis.transAxes,
                ha="center",
                va="center",
            )
        else:
            for method in panel.spec.methods:
                values = panel.estimator_median_hz[method]
                if np.isfinite(values).any():
                    axis.plot(panel.time_s, values, linewidth=0.8, label=method)
            axis.plot(
                panel.time_s,
                panel.reference_median_hz,
                color="black",
                linestyle="--",
                linewidth=1,
                label="Reference",
            )
            axis.legend(fontsize=5, ncol=2)
        axis.set_title(
            f"({panel.spec.panel_id}) {panel.spec.scenario_id}",
            loc="left",
            fontsize=8,
        )
        axis.set_xlabel("Time [s]")
        axis.set_ylabel("Frequency [Hz]")
        axis.grid(axis="y", alpha=0.2)

    axis20 = axes[2, 0]
    distribution = panel_rows["20"]
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in distribution:
        groups[(str(row["family"]), str(row["method"]))].append(float(row["rmse_hz"]))
    names = sorted(groups)
    if names:
        box_values = [[value for value in groups[name] if value > 0] for name in names]
        labels = [
            f"{family}\n{method}\n(n={len(groups[(family, method)])})"
            for family, method in names
        ]
        axis20.boxplot(box_values, tick_labels=labels, showfliers=True)
        axis20.set_yscale("log")
        axis20.tick_params(axis="x", labelrotation=45, labelsize=5)
    else:
        axis20.text(
            0.5,
            0.5,
            "RMSE records unavailable",
            transform=axis20.transAxes,
            ha="center",
            va="center",
        )
    axis20.set_title("(20) RMSE distribution; LKF2 excluded", loc="left", fontsize=8)
    axis20.set_ylabel("RMSE [Hz]")
    axis20.grid(axis="y", alpha=0.2)

    for axis, panel_id, xlabel, ylabel in (
        (axes[3, 0], "30", "CPU [µs/sample]", "MAE [mHz]"),
        (axes[3, 1], "31", "CPU [µs/sample]", "Trip risk [s]"),
    ):
        rows = [row for row in panel_rows[panel_id] if row["metric"]]
        if not rows:
            axis.text(
                0.5,
                0.5,
                "Cost measurements unavailable",
                transform=axis.transAxes,
                ha="center",
                va="center",
            )
        else:
            for row in rows:
                x = float(row["cpu_us_per_sample"])
                y = float(row["metric_display"])
                if x > 0 and y > 0:
                    axis.scatter(x, y, marker="D" if row["pareto"] else "o", s=25)
                    axis.annotate(
                        f"{row['method']} · {row['hardware_id']} · {row['policy']}",
                        (x, y),
                        fontsize=5,
                    )
            axis.set_xscale("log")
            axis.set_yscale("log")
        axis.set_title(f"({panel_id}) Cost frontier", loc="left", fontsize=8)
        axis.set_xlabel(xlabel)
        axis.set_ylabel(ylabel)
        axis.grid(True, which="both", alpha=0.18)
    fig.suptitle("P03 Figure 2 · saved trace and metric reconstruction", fontsize=12)
    return fig


def build_p03_dashboard(
    observations: tuple[DashboardObservation, ...] | list[DashboardObservation],
    temporal_traces: tuple[TrackingTrace, ...] | list[TrackingTrace],
    output_svg: Path,
) -> P03Dashboard:
    """Build all eight P03 Figure 2 panels from saved rows and traces.

    Rows remain separately addressable by panel in the companion CSV; absent
    timing data only suppresses panels 30 and 31, not the scientific panels.
    """
    saved = tuple(observations)
    profiles = {row.profile_id for row in saved}
    if len(profiles) > 1:
        raise ValueError("A dashboard must contain exactly one profile identifier")
    profile = next(iter(profiles), "empty-profile")
    for row in saved:
        if row.profile_id != profile:
            raise ValueError("Incompatible profiles")
    distribution, exclusions = _distribution_rows(saved)
    panel30, excluded30 = _cost_rows(
        saved,
        metric="mae_hz",
        panel_id="30",
        value_scale=1000.0,
    )
    panel31, excluded31 = _cost_rows(
        saved,
        metric="trip_risk_s",
        panel_id="31",
        display_floor=5e-4,
    )
    exclusions.extend(excluded30)
    exclusions.extend(excluded31)
    temporal = tuple(
        aggregate_tracking_panel(temporal_traces, panel_id)
        for panel_id in ("00", "01", "10", "11", "21")
    )
    panel_rows: dict[str, tuple[dict[str, Any], ...]] = {
        "00": (),
        "01": (),
        "10": (),
        "11": (),
        "20": tuple(distribution),
        "21": (),
        "30": tuple(panel30),
        "31": tuple(panel31),
    }
    for panel_id, panel in zip(("00", "01", "10", "11", "21"), temporal, strict=True):
        values = []
        for method in panel.spec.methods:
            for index, point in enumerate(panel.time_s):
                values.append(
                    {
                        "panel_id": panel_id,
                        "scenario": panel.spec.scenario_id,
                        "method": method,
                        "time_s": float(point),
                        "reference_hz": (
                            float(panel.reference_median_hz[index])
                            if np.isfinite(panel.reference_median_hz[index])
                            else ""
                        ),
                        "reference_n": int(panel.reference_n[index]),
                        "median_hz": (
                            float(panel.estimator_median_hz[method][index])
                            if np.isfinite(panel.estimator_median_hz[method][index])
                            else ""
                        ),
                        "n_support": int(panel.estimator_n[method][index]),
                        "fingerprint": panel.fingerprint,
                    },
                )
        panel_rows[panel_id] = tuple(values)
    output = Path(output_svg)
    if output.suffix.lower() != ".svg":
        raise ValueError("output_svg must have .svg suffix")
    output.parent.mkdir(parents=True, exist_ok=True)
    figure = _draw_dashboard(panel_rows, temporal)
    try:
        figure.savefig(
            output,
            metadata={
                "Title": "P03 Figure 2",
                "Description": "Eight panel reconstruction from saved traces and metrics.",
            },
        )
    finally:
        figure.clear()
    csv_path = output.with_suffix(".panels.csv")
    rows = [
        {**row, "profile_id": profile}
        for panel_id in _POSITIONS
        for row in panel_rows[panel_id]
    ]
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields or ["panel_id", "profile_id"])
        writer.writeheader()
        writer.writerows(rows)
    exclusion_path = output.with_suffix(".exclusions.csv")
    with exclusion_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("panel_id", "method", "reason"))
        writer.writeheader()
        writer.writerows(exclusions)
    metadata_path = output.with_suffix(".metadata.json")
    metadata_path.write_text(
        json.dumps(
            {
                "schema_version": "p03-dashboard-v1",
                "profile_id": profile,
                "panel_positions": list(_POSITIONS),
                "panel_status": {
                    "20": "ok" if distribution else "no_rmse_data",
                    "30": "ok" if panel30 else "timing_unavailable",
                    "31": "ok" if panel31 else "timing_unavailable",
                },
                "temporal_panels": [
                    {
                        "panel_id": panel.spec.panel_id,
                        "status": panel.status,
                        "fingerprint": panel.fingerprint,
                    }
                    for panel in temporal
                ],
                "rows_by_panel": {
                    panel: len(panel_rows[panel]) for panel in _POSITIONS
                },
                "input_sha256": hashlib.sha256(
                    json.dumps(
                        [asdict(item) for item in saved],
                        sort_keys=True,
                        allow_nan=False,
                    ).encode(),
                ).hexdigest(),
                "pareto_metric_units": {
                    "30": "mHz MAE versus microseconds/sample",
                    "31": "seconds versus microseconds/sample",
                },
                "panel31_display_floor_s": 5e-4,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return P03Dashboard(
        profile,
        panel_rows,
        tuple(exclusions),
        output,
        csv_path,
        exclusion_path,
        metadata_path,
    )
