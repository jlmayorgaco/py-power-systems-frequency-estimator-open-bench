"""P03 Figure 1 grid rebuilt from explicitly supplied TraceStore studies."""

from __future__ import annotations

from collections.abc import Mapping
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Literal
import xml.etree.ElementTree as ET

from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from openfreqbench.application.paired import PairedTrial
from openfreqbench.application.ports import TraceStore

SourceKind = Literal["imported", "reconstructed", "resimulated"]


@dataclass(frozen=True)
class ScenarioPanelSpec:
    """Versioned two-column axes, labels, limits, and event markers for one P03 row."""

    scenario_id: str
    voltage_title: str
    frequency_title: str
    voltage_xlim: tuple[float, float]
    frequency_xlim: tuple[float, float]
    voltage_ylim: tuple[float, float]
    frequency_ylim: tuple[float, float]
    event_times_s: tuple[float, ...]
    voltage_color: str
    frequency_color: str = "darkred"


P03_FIGURE1_VERSION = "p03-figure1-grid-v1"
P03_FIGURE1_SPECS: tuple[ScenarioPanelSpec, ...] = (
    ScenarioPanelSpec(
        "IEEE_Mag_Step",
        "(0,0) Mag Step (+10%) Voltage",
        "(0,1) Mag Step Frequency",
        (0.375, 0.625),
        (0.0, 1.5),
        (-1.35, 1.35),
        (59.95, 60.05),
        (0.5,),
        "darkblue",
    ),
    ScenarioPanelSpec(
        "IEEE_Freq_Ramp",
        "(1,0) Ramp (+5Hz/s) Voltage",
        "(1,1) Ramp Frequency",
        (0.10, 0.50),
        (0.0, 1.5),
        (-1.25, 1.25),
        (59.8, 62.0),
        (0.3,),
        "darkblue",
    ),
    ScenarioPanelSpec(
        "IEEE_Modulation",
        "(2,0) Modulation (2Hz) Voltage",
        "(2,1) Modulation Frequency",
        (0.375, 0.625),
        (0.0, 1.5),
        (-1.5, 1.5),
        (59.0, 61.0),
        (),
        "darkblue",
    ),
    ScenarioPanelSpec(
        "IEEE_Phase_Jump_60",
        "(3,0) Islanding Jump Voltage",
        "(3,1) Islanding Jump Frequency",
        (0.375, 0.625),
        (0.0, 1.5),
        (-1.25, 1.25),
        (59.5, 60.5),
        (0.5,),
        "darkblue",
    ),
    ScenarioPanelSpec(
        "IBR_Multi_Event",
        "(4,0) Multi-Evt Voltage (First Jump)",
        "(4,1) Multi-Evt Frequency Profile",
        (0.375, 0.625),
        (0.0, 2.0),
        (-1.25, 1.25),
        (56.0, 62.0),
        (0.5, 1.0),
        "indigo",
    ),
    ScenarioPanelSpec(
        "IBR_Power_Imbalance_Ringdown",
        "(5,0) Ringdown Voltage",
        "(5,1) Ringdown Frequency Profile",
        (0.375, 0.625),
        (0.0, 2.0),
        (-1.5, 1.5),
        (59.0, 61.0),
        (0.5,),
        "indigo",
    ),
)


@dataclass(frozen=True)
class _TraceRow:
    spec: ScenarioPanelSpec
    trial: PairedTrial | None
    source_kind: SourceKind | None
    plan_sha256: str | None


@dataclass(frozen=True)
class P03FigureArtifacts:
    """Paths to the SVG, exact plotted panel data, and provenance sidecar."""

    svg_path: Path
    panel_data_csv: Path
    metadata_json: Path


def _resolve_rows(
    stores: Mapping[str, TraceStore | None],
    source_by_scenario: Mapping[str, SourceKind],
    seed_by_scenario: Mapping[str, int],
) -> tuple[_TraceRow, ...]:
    expected = {spec.scenario_id for spec in P03_FIGURE1_SPECS}
    if (
        set(stores) - expected
        or set(source_by_scenario) - expected
        or set(seed_by_scenario) - expected
    ):
        raise ValueError("Received a scenario outside the versioned P03 Figure 1 grid")
    rows = []
    for spec in P03_FIGURE1_SPECS:
        store = stores.get(spec.scenario_id)
        if store is None:
            if spec.scenario_id in source_by_scenario:
                raise ValueError(
                    "A missing TraceStore cannot have a source classification",
                )
            rows.append(_TraceRow(spec, None, None, None))
            continue
        source_kind = source_by_scenario.get(spec.scenario_id)
        if source_kind not in ("imported", "reconstructed", "resimulated"):
            raise ValueError(
                f"Missing explicit source classification for {spec.scenario_id}",
            )
        info = store.metadata()
        plan = info.get("plan")
        if (
            not isinstance(plan, dict)
            or plan.get("scenario", {}).get("id") != spec.scenario_id
        ):
            raise ValueError(f"TraceStore plan does not identify {spec.scenario_id}")
        seeds = plan.get("seeds")
        if not isinstance(seeds, list) or not seeds:
            raise ValueError(f"TraceStore plan has no seeds for {spec.scenario_id}")
        seed = seed_by_scenario.get(spec.scenario_id, seeds[0])
        if type(seed) is not int or seed not in seeds:
            raise ValueError(
                f"Selected seed is not in the {spec.scenario_id} TraceStore plan",
            )
        trial = next((item for item in store.read() if item.case.seed == seed), None)
        if trial is None or trial.case.scenario_id != spec.scenario_id:
            raise ValueError(
                f"Selected seed {seed} is missing from {spec.scenario_id} TraceStore",
            )
        if trial.signal_sha256 != trial.case.signal_sha256():
            raise ValueError(
                f"Signal identity mismatch for {spec.scenario_id} seed {seed}",
            )
        rows.append(_TraceRow(spec, trial, source_kind, info.get("plan_sha256")))
    return tuple(rows)


def _draw_row(
    axis: Axes,
    row: _TraceRow,
    *,
    column: Literal["voltage", "frequency"],
) -> None:
    spec = row.spec
    if column == "voltage":
        title = spec.voltage_title
        xlim, ylim = spec.voltage_xlim, spec.voltage_ylim
        axis.set_ylabel("V [pu]")
        color = spec.voltage_color
    else:
        title = spec.frequency_title
        xlim, ylim = spec.frequency_xlim, spec.frequency_ylim
        axis.set_ylabel("f [Hz]")
        color = spec.frequency_color
    axis.set_title(title, loc="left", fontsize=8.5, fontweight="bold", pad=4)
    axis.set_xlim(xlim)
    axis.set_ylim(ylim)
    axis.set_xlabel("Time [s]")
    axis.grid(axis="y", color="#d9e0e5", linewidth=0.6)
    axis.spines[["top", "right"]].set_visible(False)
    axis.tick_params(labelsize=7, direction="out", length=2)
    for event_time in spec.event_times_s:
        if xlim[0] <= event_time <= xlim[1]:
            axis.axvline(
                event_time,
                color="#a52a2a",
                linewidth=0.85,
                linestyle="--",
                zorder=1,
            )
    trial = row.trial
    if trial is None:
        axis.text(
            0.5,
            0.52,
            "Signal unavailable in supplied TraceStore\nNo replacement waveform used",
            transform=axis.transAxes,
            ha="center",
            va="center",
            fontsize=8,
            color="#606970",
            bbox={
                "boxstyle": "round,pad=0.35",
                "facecolor": "#f4f6f7",
                "edgecolor": "#bcc5cb",
            },
        )
        return
    case = trial.case
    values = case.v_pu if column == "voltage" else case.reference_hz
    if values is None:
        axis.text(
            0.5,
            0.52,
            "Reference unavailable in TraceStore",
            transform=axis.transAxes,
            ha="center",
            va="center",
            fontsize=8,
            color="#606970",
        )
        return
    axis.plot(case.t_s, values, color=color, linewidth=0.9, zorder=2)
    if column == "voltage":
        seed_label = (
            f"seed {case.seed} · {row.source_kind} · SHA {trial.signal_sha256[:10]}"
        )
        axis.text(
            0.99,
            0.96,
            seed_label,
            transform=axis.transAxes,
            ha="right",
            va="top",
            fontsize=6.1,
        )


def _figure(rows: tuple[_TraceRow, ...]) -> tuple[Figure, str]:
    figure = Figure(figsize=(13.8, 10.2), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(len(P03_FIGURE1_SPECS), 2, squeeze=False)
    for index, row in enumerate(rows):
        _draw_row(axes[index, 0], row, column="voltage")
        _draw_row(axes[index, 1], row, column="frequency")
    figure.suptitle(
        "P03 Figure 1 · six scenario signals",
        fontsize=13,
        fontweight="bold",
    )
    origins = "; ".join(
        f"{row.spec.scenario_id}: {row.source_kind or 'missing'}" for row in rows
    )
    description = (
        "Six P03 scenarios in the declared row order, with voltage in per unit on the left "
        "and reference frequency in hertz on the right. Dashed vertical lines mark declared "
        "events. Missing TraceStore signals are labeled in both panels and are not replaced. "
        f"Source status by row: {origins}."
    )
    return figure, description


def _write_accessible_svg(path: Path, title: str, description: str) -> None:
    namespace = "http://www.w3.org/2000/svg"
    ET.register_namespace("", namespace)
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    ET.register_namespace("dc", "http://purl.org/dc/elements/1.1/")
    ET.register_namespace("cc", "http://creativecommons.org/ns#")
    ET.register_namespace("rdf", "http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    tree = ET.parse(path)
    root = tree.getroot()
    title_node = ET.Element(f"{{{namespace}}}title", {"id": "p03-fig1-title"})
    title_node.text = title
    description_node = ET.Element(
        f"{{{namespace}}}desc",
        {"id": "p03-fig1-description"},
    )
    description_node.text = description
    root.insert(0, description_node)
    root.insert(0, title_node)
    root.set("role", "img")
    root.set("aria-labelledby", "p03-fig1-title p03-fig1-description")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _write_panel_data(path: Path, rows: tuple[_TraceRow, ...]) -> None:
    fields = (
        "scenario_id",
        "seed",
        "source_kind",
        "signal_sha256",
        "sample_index",
        "time_s",
        "voltage_pu",
        "frequency_reference_hz",
    )
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            trial = row.trial
            if trial is None:
                writer.writerow(
                    {
                        "scenario_id": row.spec.scenario_id,
                        "source_kind": "missing",
                        "sample_index": "",
                    },
                )
                continue
            case = trial.case
            for index, (time, voltage) in enumerate(
                zip(case.t_s, case.v_pu, strict=True),
            ):
                writer.writerow(
                    {
                        "scenario_id": row.spec.scenario_id,
                        "seed": case.seed,
                        "source_kind": row.source_kind,
                        "signal_sha256": trial.signal_sha256,
                        "sample_index": index,
                        "time_s": float(time),
                        "voltage_pu": float(voltage),
                        "frequency_reference_hz": (
                            ""
                            if case.reference_hz is None
                            else float(case.reference_hz[index])
                        ),
                    },
                )


def plot_p03_scenarios(
    stores: Mapping[str, TraceStore | None],
    out_path: Path,
    *,
    source_by_scenario: Mapping[str, SourceKind] | None = None,
    seed_by_scenario: Mapping[str, int] | None = None,
) -> P03FigureArtifacts:
    """Draw six P03 rows from explicit TraceStores and export SVG, CSV, and provenance JSON.

    For each nonempty store, the first planned seed is used unless a seed is
    selected explicitly. Every chosen row has one signal SHA-256 identity and
    an explicit source kind; absent stores reserve both panels without synthesis.
    """
    sources = source_by_scenario or {}
    seeds = seed_by_scenario or {}
    rows = _resolve_rows(stores, sources, seeds)
    figure, description = _figure(rows)
    svg_path = Path(out_path)
    if svg_path.suffix.lower() != ".svg":
        raise ValueError("out_path must use the .svg extension")
    csv_path = svg_path.with_suffix(".panels.csv")
    metadata_path = svg_path.with_suffix(".metadata.json")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    title = "P03 Figure 1: six scenario signals"
    try:
        figure.savefig(svg_path, metadata={"Title": title, "Description": description})
    finally:
        figure.clear()
    _write_accessible_svg(svg_path, title, description)
    _write_panel_data(csv_path, rows)
    metadata = {
        "schema_version": P03_FIGURE1_VERSION,
        "title": title,
        "description": description,
        "rows": [
            {
                **asdict(row.spec),
                "status": "missing" if row.trial is None else "present",
                "origin": row.source_kind,
                "seed": None if row.trial is None else row.trial.case.seed,
                "signal_sha256": None if row.trial is None else row.trial.signal_sha256,
                "trace_store_plan_sha256": row.plan_sha256,
                "sample_count": (
                    0 if row.trial is None else int(row.trial.case.t_s.size)
                ),
                "missing_reason": (
                    "No matching TraceStore supplied" if row.trial is None else None
                ),
                "frequency_reference_available": (
                    False
                    if row.trial is None
                    else row.trial.case.reference_hz is not None
                ),
            }
            for row in rows
        ],
    }
    metadata_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return P03FigureArtifacts(svg_path, csv_path, metadata_path)
