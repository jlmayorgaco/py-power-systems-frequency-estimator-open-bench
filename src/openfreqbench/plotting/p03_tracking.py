"""Reconstruct five P03 temporal panels from saved per-seed traces only."""

from __future__ import annotations

from collections.abc import Iterable
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Literal

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
from numpy.typing import NDArray

TrackingMode = Literal["historical", "revised"]
TimeOrigin = Literal["event", "absolute"]
FloatVector = NDArray[np.float64]
BoolVector = NDArray[np.bool_]


@dataclass(frozen=True)
class TrackingPanelSpec:
    """Versioned grid, method order, alignment, and axes for one historical panel."""

    panel_id: str
    scenario_id: str
    methods: tuple[str, ...]
    time_window_s: tuple[float, float]
    default_event_s: float
    time_origin: TimeOrigin = "event"
    y_limits_hz: tuple[float, float] | None = None


P03_TRACKING_VERSION = "p03-tracking-grid-v1"
P03_TRACKING_SPECS: tuple[TrackingPanelSpec, ...] = (
    TrackingPanelSpec(
        "00",
        "IEEE_Phase_Jump_60",
        ("SOGI-FLL", "SOGI-PLL", "EKF", "UKF", "IPDFT"),
        (-0.06, 0.24),
        0.0,
    ),
    TrackingPanelSpec(
        "01",
        "IEEE_Freq_Ramp",
        ("SOGI-PLL", "Koopman (RK-DPMU)", "IPDFT", "EKF", "UKF"),
        (-0.05, 0.20),
        0.0,
    ),
    TrackingPanelSpec(
        "10",
        "IBR_Multi_Event",
        ("SOGI-PLL", "EKF", "UKF", "IPDFT"),
        (-0.03, 0.85),
        0.5,
    ),
    TrackingPanelSpec(
        "11",
        "IBR_Power_Imbalance_Ringdown",
        ("SOGI-PLL", "RA-EKF", "UKF", "IPDFT"),
        (-0.18, 0.62),
        1.0,
        y_limits_hz=(58.95, 60.35),
    ),
    TrackingPanelSpec(
        "21",
        "IBR_Harmonics_Large",
        ("EKF", "IPDFT", "Prony", "UKF", "SOGI-PLL"),
        (0.10, 0.20),
        0.0,
        time_origin="absolute",
        y_limits_hz=(59.90, 60.03),
    ),
)


@dataclass(frozen=True)
class TrackingTrace:
    """One estimator result and its shared reference for one scenario and seed."""

    scenario_id: str
    estimator_id: str
    seed: int
    time_s: FloatVector
    estimate_hz: FloatVector
    valid: BoolVector
    reference_hz: FloatVector
    event_time_s: float | None
    input_sha256: str

    def __post_init__(self) -> None:
        time = np.asarray(self.time_s, dtype=np.float64).copy()
        estimate = np.asarray(self.estimate_hz, dtype=np.float64).copy()
        raw_valid = np.asarray(self.valid)
        reference = np.asarray(self.reference_hz, dtype=np.float64).copy()
        if raw_valid.dtype.kind != "b":
            raise ValueError("valid must be a boolean vector")
        valid = raw_valid.copy()
        if (
            not self.scenario_id
            or not self.estimator_id
            or type(self.seed) is not int
            or self.seed < 0
        ):
            raise ValueError(
                "Expected scenario and estimator IDs and a nonnegative seed",
            )
        if (
            time.ndim != 1
            or time.size < 2
            or estimate.shape != time.shape
            or reference.shape != time.shape
            or valid.shape != time.shape
        ):
            raise ValueError(
                "Trace time, estimate, validity, and reference must be matching vectors",
            )
        if not np.isfinite(time).all() or np.any(np.diff(time) <= 0):
            raise ValueError("Trace time must be finite and strictly increasing")
        if self.event_time_s is not None and not np.isfinite(self.event_time_s):
            raise ValueError("event_time_s must be finite or None")
        if not isinstance(self.input_sha256, str):
            raise ValueError("input_sha256 must be a string")
        for name, array in (
            ("time_s", time),
            ("estimate_hz", estimate),
            ("valid", valid),
            ("reference_hz", reference),
        ):
            array.setflags(write=False)
            object.__setattr__(self, name, array)


@dataclass(frozen=True)
class TrackingPanel:
    """Median curves, pointwise support, shared reference, and input fingerprints."""

    spec: TrackingPanelSpec
    mode: TrackingMode
    time_s: FloatVector
    reference_median_hz: FloatVector
    reference_n: NDArray[np.int64]
    estimator_median_hz: dict[str, FloatVector]
    estimator_n: dict[str, NDArray[np.int64]]
    seeds_by_estimator: dict[str, tuple[int, ...]]
    fingerprints_by_estimator: dict[str, tuple[str, ...]]
    fingerprint: str
    status: str


@dataclass(frozen=True)
class P03TrackingArtifacts:
    """Output paths for the five-panel figure and its exact tabular series."""

    svg_path: Path
    data_csv: Path
    metadata_json: Path


def _aligned_time(trace: TrackingTrace, spec: TrackingPanelSpec) -> FloatVector:
    if spec.time_origin == "absolute":
        return trace.time_s
    event = spec.default_event_s if trace.event_time_s is None else trace.event_time_s
    return trace.time_s - event


def _interpolate_trace(
    trace: TrackingTrace,
    grid_s: FloatVector,
    spec: TrackingPanelSpec,
    mode: TrackingMode,
    *,
    reference: bool,
) -> FloatVector:
    time = _aligned_time(trace, spec)
    values = trace.reference_hz if reference else trace.estimate_hz
    usable = np.isfinite(time) & np.isfinite(values)
    if not reference and mode == "revised":
        usable &= trace.valid
    output = np.full(grid_s.shape, np.nan, dtype=np.float64)
    if mode == "historical" or reference:
        indices = np.flatnonzero(usable)
        if indices.size < 2:
            return output
        t = time[indices]
        y = values[indices]
        grid_mask = (grid_s >= t[0]) & (grid_s <= t[-1])
        output[grid_mask] = np.interp(grid_s[grid_mask], t, y)
        return output

    indices = np.flatnonzero(usable)
    if indices.size < 2:
        return output
    split_points = np.flatnonzero(np.diff(indices) != 1) + 1
    for segment in np.split(indices, split_points):
        if segment.size < 2:
            continue
        left, right = time[segment[0]], time[segment[-1]]
        grid_mask = (grid_s >= left) & (grid_s <= right)
        output[grid_mask] = np.interp(grid_s[grid_mask], time[segment], values[segment])
    return output


def _compatible_references(traces: list[TrackingTrace], scenario_id: str) -> None:
    by_seed: dict[int, TrackingTrace] = {}
    for trace in traces:
        prior = by_seed.get(trace.seed)
        if prior is None:
            by_seed[trace.seed] = trace
            continue
        if (
            prior.input_sha256
            and trace.input_sha256
            and prior.input_sha256 != trace.input_sha256
        ):
            raise ValueError(
                f"Input fingerprints differ for {scenario_id} seed {trace.seed}",
            )
        if prior.time_s.shape != trace.time_s.shape or not np.allclose(
            prior.time_s,
            trace.time_s,
            rtol=0.0,
            atol=1e-12,
        ):
            raise ValueError(
                f"Reference time grids differ for {scenario_id} seed {trace.seed}",
            )
        if not np.allclose(
            prior.reference_hz,
            trace.reference_hz,
            rtol=0.0,
            atol=1e-12,
            equal_nan=True,
        ):
            raise ValueError(
                f"Reference curves differ for {scenario_id} seed {trace.seed}",
            )


def _median_and_support(
    curves: list[FloatVector],
    grid: FloatVector,
) -> tuple[FloatVector, NDArray[np.int64]]:
    matrix = np.vstack(curves) if curves else np.empty((0, grid.size), dtype=np.float64)
    support = np.count_nonzero(np.isfinite(matrix), axis=0).astype(np.int64)
    median = np.full(grid.shape, np.nan, dtype=np.float64)
    for index, values in enumerate(matrix.T):
        finite = values[np.isfinite(values)]
        if finite.size:
            median[index] = float(np.median(finite))
    return median, support


def aggregate_tracking_panel(
    traces: Iterable[TrackingTrace],
    panel_id: str,
    *,
    mode: TrackingMode = "revised",
    n_points: int = 900,
) -> TrackingPanel:
    """Aggregate one panel from saved curves; no estimator or benchmark engine is called."""
    if mode not in ("historical", "revised"):
        raise ValueError("mode must be 'historical' or 'revised'")
    if type(n_points) is not int or n_points != 900:
        raise ValueError("P03 tracking panels use exactly 900 grid points")
    try:
        spec = next(item for item in P03_TRACKING_SPECS if item.panel_id == panel_id)
    except StopIteration as error:
        raise ValueError(f"Unknown P03 tracking panel {panel_id!r}") from error
    selected = [trace for trace in traces if trace.scenario_id == spec.scenario_id]
    if any(trace.estimator_id not in spec.methods for trace in selected):
        raise ValueError(f"Unexpected estimator in panel {panel_id}")
    keys = [(trace.estimator_id, trace.seed) for trace in selected]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate estimator and seed trace")
    _compatible_references(selected, spec.scenario_id)

    grid = np.linspace(*spec.time_window_s, n_points, dtype=np.float64)
    reference_by_seed: dict[int, FloatVector] = {}
    for trace in selected:
        reference_by_seed.setdefault(
            trace.seed,
            _interpolate_trace(trace, grid, spec, mode, reference=True),
        )
    reference_median, reference_n = _median_and_support(
        list(reference_by_seed.values()),
        grid,
    )

    estimator_median: dict[str, FloatVector] = {}
    estimator_n: dict[str, NDArray[np.int64]] = {}
    seed_map: dict[str, tuple[int, ...]] = {}
    fingerprint_map: dict[str, tuple[str, ...]] = {}
    digest = hashlib.sha256()
    digest.update(
        json.dumps(
            {"panel": panel_id, "mode": mode, "version": P03_TRACKING_VERSION},
        ).encode(),
    )
    digest.update(grid.tobytes())
    for estimator in spec.methods:
        runs = sorted(
            (trace for trace in selected if trace.estimator_id == estimator),
            key=lambda trace: trace.seed,
        )
        curves = [
            _interpolate_trace(trace, grid, spec, mode, reference=False)
            for trace in runs
        ]
        median, support = _median_and_support(curves, grid)
        estimator_median[estimator] = median
        estimator_n[estimator] = support
        seed_map[estimator] = tuple(trace.seed for trace in runs)
        fingerprint_map[estimator] = tuple(trace.input_sha256 for trace in runs)
        digest.update(estimator.encode())
        for trace, curve in zip(runs, curves, strict=True):
            digest.update(str(trace.seed).encode())
            digest.update(trace.input_sha256.encode())
            digest.update(curve.tobytes())
    digest.update(reference_median.tobytes())
    status = "ok" if selected else "no_records"
    for array in (
        grid,
        reference_median,
        reference_n,
        *estimator_median.values(),
        *estimator_n.values(),
    ):
        array.setflags(write=False)
    return TrackingPanel(
        spec,
        mode,
        grid,
        reference_median,
        reference_n,
        estimator_median,
        estimator_n,
        seed_map,
        fingerprint_map,
        digest.hexdigest(),
        status,
    )


def _draw_figure(panels: tuple[TrackingPanel, ...]) -> Figure:
    figure = Figure(figsize=(12.5, 10.0), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(3, 2, squeeze=False)
    flat_axes = [axes[0, 0], axes[0, 1], axes[1, 0], axes[1, 1], axes[2, 0]]
    for axis, panel in zip(flat_axes, panels, strict=True):
        if panel.status == "no_records":
            axis.text(
                0.5,
                0.5,
                "No saved traces for this panel",
                transform=axis.transAxes,
                ha="center",
                va="center",
            )
        else:
            axis.plot(
                panel.time_s,
                panel.reference_median_hz,
                color="black",
                linestyle="--",
                linewidth=1.4,
                label="Reference",
            )
            for method in panel.spec.methods:
                curve = panel.estimator_median_hz[method]
                if np.isfinite(curve).any():
                    axis.plot(panel.time_s, curve, linewidth=1.0, label=method)
            axis.text(
                0.99,
                0.02,
                f"Reference support n={int(np.max(panel.reference_n, initial=0))}; "
                f"curve n range {min((int(np.max(x, initial=0)) for x in panel.estimator_n.values()), default=0)}-"
                f"{max((int(np.max(x, initial=0)) for x in panel.estimator_n.values()), default=0)}",
                transform=axis.transAxes,
                ha="right",
                va="bottom",
                fontsize=6.4,
            )
            axis.legend(loc="best", fontsize=6.5, ncol=2, frameon=True)
        axis.axvline(0.0, color="#777777", linestyle=":", linewidth=0.8)
        axis.set_title(
            f"Panel {panel.spec.panel_id} · {panel.spec.scenario_id} · {panel.mode}",
            loc="left",
            fontsize=8.5,
            fontweight="bold",
        )
        axis.set_xlim(panel.spec.time_window_s)
        if panel.spec.y_limits_hz is not None:
            axis.set_ylim(panel.spec.y_limits_hz)
        axis.set_xlabel(
            "Time [s]" if panel.spec.time_origin == "event" else "Time [s, absolute]",
        )
        axis.set_ylabel("Frequency [Hz]")
        axis.grid(axis="y", color="#d9e0e5", linewidth=0.6)
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(labelsize=7)
    axes[2, 1].axis("off")
    figure.suptitle(
        f"P03 Figure 2 · aligned tracking · {panels[0].mode}",
        fontsize=12,
        fontweight="bold",
    )
    return figure


def plot_p03_tracking(
    traces: Iterable[TrackingTrace],
    out_path: Path,
    *,
    mode: TrackingMode = "revised",
) -> P03TrackingArtifacts:
    """Write the five saved-trace panels plus pointwise medians and support counts."""
    saved = tuple(traces)
    panels = tuple(
        aggregate_tracking_panel(saved, spec.panel_id, mode=mode)
        for spec in P03_TRACKING_SPECS
    )
    figure = _draw_figure(panels)
    svg_path = Path(out_path)
    if svg_path.suffix.lower() != ".svg":
        raise ValueError("out_path must use the .svg extension")
    data_path = svg_path.with_suffix(".panels.csv")
    metadata_path = svg_path.with_suffix(".metadata.json")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        figure.savefig(
            svg_path,
            metadata={
                "Title": "P03 Figure 2 temporal panels",
                "Description": "Five aligned temporal panels; time, reference, estimator medians, pointwise support, and source fingerprints are exported in the companion CSV and JSON.",
            },
        )
    finally:
        figure.clear()

    fields = (
        "panel_id",
        "scenario_id",
        "mode",
        "time_origin",
        "time_s",
        "reference_hz",
        "reference_n",
        "estimator_id",
        "median_hz",
        "n_support",
        "seeds",
        "input_fingerprints",
        "panel_fingerprint",
    )
    with data_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for panel in panels:
            for method in panel.spec.methods:
                for index, time_s in enumerate(panel.time_s):
                    median = panel.estimator_median_hz[method][index]
                    reference = panel.reference_median_hz[index]
                    writer.writerow(
                        {
                            "panel_id": panel.spec.panel_id,
                            "scenario_id": panel.spec.scenario_id,
                            "mode": mode,
                            "time_origin": panel.spec.time_origin,
                            "time_s": float(time_s),
                            "reference_hz": (
                                "" if not np.isfinite(reference) else float(reference)
                            ),
                            "reference_n": int(panel.reference_n[index]),
                            "estimator_id": method,
                            "median_hz": (
                                "" if not np.isfinite(median) else float(median)
                            ),
                            "n_support": int(panel.estimator_n[method][index]),
                            "seeds": ";".join(
                                str(seed) for seed in panel.seeds_by_estimator[method]
                            ),
                            "input_fingerprints": ";".join(
                                panel.fingerprints_by_estimator[method],
                            ),
                            "panel_fingerprint": panel.fingerprint,
                        },
                    )
    metadata = {
        "schema_version": P03_TRACKING_VERSION,
        "mode": mode,
        "interpolation": (
            "Finite values are linearly interpolated across interior gaps for historical reproduction."
            if mode == "historical"
            else "Only contiguous adjacent samples with valid=true and finite estimates are interpolated."
        ),
        "n_points": 900,
        "panels": [
            {
                "panel_id": panel.spec.panel_id,
                "scenario_id": panel.spec.scenario_id,
                "time_origin": panel.spec.time_origin,
                "time_window_s": panel.spec.time_window_s,
                "methods": panel.spec.methods,
                "status": panel.status,
                "fingerprint": panel.fingerprint,
                "seeds_by_estimator": panel.seeds_by_estimator,
                "fingerprints_by_estimator": panel.fingerprints_by_estimator,
            }
            for panel in panels
        ],
    }
    metadata_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return P03TrackingArtifacts(svg_path, data_path, metadata_path)
