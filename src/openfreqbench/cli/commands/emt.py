"""Expose the fixed ngspice case without accepting external netlists."""

from pathlib import Path
from subprocess import TimeoutExpired
from typing import Annotated

import typer

from openfreqbench.application.ieee13_emt import benchmark


def emt_cmd(
    feeder: Annotated[
        Path,
        typer.Option(help="Output directory of scripts/ieee13_case.py."),
    ],
    ngspice: Annotated[
        Path,
        typer.Option(help="Path to a trusted ngspice executable."),
    ],
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New results directory."),
    ],
) -> None:
    """Check a reduced IEEE 13-node RL line against ngspice and an analytic solution."""
    try:
        summary = benchmark(feeder, ngspice, output)
    except (OSError, ValueError, RuntimeError, TimeoutExpired) as exc:
        raise typer.BadParameter(str(exc)) from exc
    peak = max(summary["comparison"]["fine_peak_pu"])
    typer.echo(f"Verified three phases. Maximum voltage difference {peak:.6g} pu.")
    typer.echo(summary["scope"])
