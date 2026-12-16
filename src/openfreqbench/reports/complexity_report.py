"""Composable "Algorithmic Complexity" report section for measured profiles."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.transforms import Bbox

from openfreqbench.profiling.complexity import (
    ComplexityFit,
    ProfileSource,
    fit_complexity,
)
from openfreqbench.profiling.complexity_plot import plot_complexity_curves
from openfreqbench.profiling.complexity_summary import (
    ComplexitySummary,
    summarize_complexity,
)


@dataclass(frozen=True)
class ComplexityReportSection:
    fits: Mapping[str, ComplexityFit]
    classifications: Mapping[str, ComplexitySummary]
    plot: Figure
    source: ProfileSource


def build_complexity_section(
    profiles: Mapping[str, tuple[Sequence[int | float], Sequence[int | float]]],
    *,
    source: ProfileSource,
    scale: Literal["linear", "log-log"] = "linear",
) -> ComplexityReportSection:
    """Create fit, heuristic class, and plot data for a report section."""
    if not profiles:
        raise ValueError("at least one complexity profile is required")
    fits: dict[str, ComplexityFit] = {}
    classes: dict[str, ComplexitySummary] = {}
    for name in sorted(profiles):
        sizes, tte_ns = profiles[name]
        fits[name] = fit_complexity(sizes, tte_ns, estimator=name, source=source)
        classes[name] = summarize_complexity(
            sizes,
            tte_ns,
            estimator=name,
            source=source,
        )
    figure, _ = plot_complexity_curves(
        profiles,
        fits,
        scale=scale,
        classifications=classes,
    )
    return ComplexityReportSection(fits, classes, figure, source)


def append_complexity_section(
    pdf: PdfPages,
    section: ComplexityReportSection,
) -> None:
    """Append an Algorithmic Complexity table page and plot page to a PDF."""
    page = Figure(figsize=(8.27, 11.69), constrained_layout=True)
    FigureCanvasAgg(page)
    axis = page.subplots()
    axis.axis("off")
    source_note = (
        "Measured execution times"
        if section.source == "measured"
        else "SYNTHETIC PROFILE — NOT MEASURED EXECUTION TIME"
    )
    axis.set_title("Algorithmic Complexity", loc="left", fontsize=18, weight="bold")
    axis.text(0.0, 0.96, source_note, transform=axis.transAxes, fontsize=10)
    rows = []
    for name in sorted(section.fits):
        fit = section.fits[name]
        summary = section.classifications[name]
        rows.append(
            [
                name,
                summary.complexity_class,
                f"{fit.slope_ns_per_sample:.4g}",
                f"{fit.r_squared:.4f}",
                fit.source,
            ],
        )
    table = axis.table(
        cellText=rows,
        colLabels=["Estimator", "Heuristic class", "Slope (ns/N)", "R²", "Source"],
        cellLoc="left",
        colLoc="left",
        loc="upper left",
        bbox=Bbox.from_bounds(0.0, 0.65, 1.0, 0.25),
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    table.scale(1.0, 1.4)
    if section.source == "synthetic":
        axis.text(
            0.0,
            0.58,
            "Synthetic estimates are for emulation only and must not be cited as measured TTE.",
            transform=axis.transAxes,
            fontsize=9,
            wrap=True,
        )
    pdf.savefig(page)
    pdf.savefig(section.plot)


def export_complexity_pdf(
    section: ComplexityReportSection,
    path: Path,
    *,
    git_sha: str | None = None,
    build_time: datetime | None = None,
) -> None:
    """Write a standalone two-page complexity report, refusing overwrite."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        path.open("xb") as stream,
        PdfPages(
            stream,
            metadata={
                "Title": "Algorithmic Complexity",
                "CreationDate": build_time,
                "ModDate": build_time,
                "Subject": f"git_sha={git_sha or 'unavailable'} build_time={build_time.astimezone(timezone.utc).isoformat() if build_time else 'unavailable'}",
            },
        ) as pdf,
    ):
        append_complexity_section(pdf, section)
