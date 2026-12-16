"""Local CLI for scoring phase estimates against a second record."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.application.reference import (
    RecordKind,
    ReferenceProtocol,
    score_reference,
)
from openfreqbench.io.reference import read_phase, read_reference
from openfreqbench.io.trace_store import file_hash, write_json


def reference_cmd(
    phase: Annotated[
        Path,
        typer.Argument(help="Voltage phase CSV (time_ns,angle_deg)."),
    ],
    reference: Annotated[
        Path,
        typer.Argument(help="Separate CSV (time_ns,frequency_hz)."),
    ],
    nominal_hz: Annotated[
        int,
        typer.Option(help="Phase rotation frequency, 50 or 60 Hz."),
    ],
    report_rate_hz: Annotated[
        int,
        typer.Option(help="Voltage phase reports per second."),
    ],
    reference_rate_hz: Annotated[
        int,
        typer.Option(help="Frequency samples per second."),
    ],
    kind: Annotated[RecordKind, typer.Option(help="Declared record origin.")],
    phase_source: Annotated[str, typer.Option(help="Public phase source ID.")],
    reference_source: Annotated[
        str,
        typer.Option(help="Independent frequency source ID."),
    ],
    time_base: Annotated[str, typer.Option(help="Shared time origin and clock ID.")],
    uncertainty_mhz: Annotated[
        float | None,
        typer.Option(
            help="Reference standard uncertainty in mHz. Optional for field and setpoint records.",
        ),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("-o", "--output", help="New JSON file."),
    ] = None,
) -> None:
    """Compare voltage phase estimates with an independent local frequency record."""
    try:
        protocol = ReferenceProtocol(
            nominal_hz=nominal_hz,
            report_rate_hz=report_rate_hz,
            reference_rate_hz=reference_rate_hz,
            kind=kind,
            phase_source=phase_source,
            reference_source=reference_source,
            time_base=time_base,
            uncertainty_mhz=uncertainty_mhz,
        )
        if phase.samefile(reference):
            raise ValueError("Use separate phase and reference files")
        phase_hash, reference_hash = file_hash(phase), file_hash(reference)
        if phase_hash == reference_hash:
            raise ValueError("Identical files cannot establish independence")
        result = score_reference(read_phase(phase), read_reference(reference), protocol)
        if phase_hash != file_hash(phase) or reference_hash != file_hash(reference):
            raise ValueError("An input changed during processing")
        result.update(phase_sha256=phase_hash, reference_sha256=reference_hash)
        payload = json.dumps(result, allow_nan=False, indent=2)
        if output is None:
            typer.echo(payload)
        else:
            write_json(output, result)
            typer.echo(str(output))
    except (ValueError, OSError, ArithmeticError) as exc:
        raise typer.BadParameter(str(exc)) from exc
