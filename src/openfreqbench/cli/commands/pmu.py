"""Offline entry point for the field protocol."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.application.field import agreement
from openfreqbench.io.field_pmu import iter_pmu
from openfreqbench.io.trace_store import file_hash, write_json


def pmu_cmd(
    recording: Annotated[
        Path,
        typer.Argument(help="KIOS-format, 50 Hz nominal PMU CSV."),
    ],
    output: Annotated[
        Path | None,
        typer.Option("-o", "--output", help="New JSON file."),
    ] = None,
) -> None:
    """Compare phase-derived and instrument-reported frequency on a 20 ms grid."""
    try:
        before = file_hash(recording)
        result = agreement(iter_pmu(recording))
        if before != file_hash(recording):
            raise ValueError("Recording changed during processing")
        result["sha256"] = before
        payload = json.dumps(result, allow_nan=False, indent=2)
        if output is None:
            typer.echo(payload)
        else:
            write_json(output, result)
            typer.echo(str(output))
    except (ValueError, OSError, OverflowError) as exc:
        raise typer.BadParameter(str(exc)) from exc
