"""Export a trace and its exact numerical values for review."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer


def event_figure_cmd(
    source: Annotated[
        Path,
        typer.Argument(help="CSV with time_s,voltage_pu,reference_hz,estimate_hz."),
    ],
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New bundle directory."),
    ],
    event_s: Annotated[
        float,
        typer.Option(
            "--event-s",
            help="Time of the event on the source clock, in seconds.",
        ),
    ],
    zoom_ms: Annotated[
        float,
        typer.Option(
            "--zoom-ms",
            help="Total width of the event window in milliseconds.",
        ),
    ] = 30.0,
    case: Annotated[
        str | None,
        typer.Option(help="Panel trace case F34 or F35."),
    ] = None,
    method: Annotated[
        str | None,
        typer.Option(help="Exact estimator column in trace.csv."),
    ] = None,
) -> None:
    """Export a full trace and synchronized event detail as SVG, PDF and CSV."""
    from openfreqbench.plotting.event_bundle import export_event_bundle

    try:
        directory = export_event_bundle(
            source,
            output,
            event_s=event_s,
            zoom_ms=zoom_ms,
            case=case,
            method=method,
        )
    except (ValueError, OSError) as error:
        typer.echo(f"Cannot export event figure. {error}", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"Event figure and source table saved in {directory}")
