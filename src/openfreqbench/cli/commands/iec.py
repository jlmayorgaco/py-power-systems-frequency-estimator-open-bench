"""Run one class or the complete set of supported measurement screens."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.application.iec_2018 import screen


def iec_cmd(
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New results directory."),
    ],
    method: Annotated[
        list[str] | None,
        typer.Option(
            "--method",
            help="Repeat for multiple IDs. Defaults to DynamicPhasor, TFT and ZeroCrossing.",
        ),
    ] = None,
    nominal: Annotated[
        int | None,
        typer.Option(help="50 or 60 Hz. Omit for both."),
    ] = None,
    pmu_class: Annotated[
        str | None,
        typer.Option("--class", help="P or M. Omit for both."),
    ] = None,
) -> None:
    """Compare causal frequency and direct ROCOF to selected IEC/IEEE 2018 limits."""
    try:
        summary = screen(output, method or [], nominal, pmu_class)
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    cases = summary["cases"]
    count = sum(len(row["methods"]) for row in cases)
    typer.echo(
        f"{len(cases)} cases, {count} method evaluations. See {output / 'summary.json'}",
    )
    typer.echo(summary["scope"])
