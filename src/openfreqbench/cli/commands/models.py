"""Catalog and timed diagnostic report for the data-driven registry."""

from pathlib import Path
from typing import Annotated

import typer


def models_cmd(
    output: Annotated[
        Path,
        typer.Option("-o", "--output", help="New report directory."),
    ],
    weights: Annotated[
        Path | None,
        typer.Option(
            "--weights",
            help="Optional pinned PI_GRU file. No implicit checkpoint.",
        ),
    ] = None,
) -> None:
    """Audit model identity, availability and streaming costs on three synthetic tones."""
    from openfreqbench.application.model_audit import inspect_models
    from openfreqbench.reports.model_audit import write_report

    try:
        result = inspect_models(output, weights)
        write_report(output, result)
    except (ValueError, OSError) as exc:
        typer.echo(f"Model audit failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo("Streaming diagnostics | future samples | preparation ms | us per input")
    for row in result["models"]:
        duration = row["preparation_ms"]
        cost = row["inference_us_per_sample"]
        prep = "n/a" if duration is None else f"{duration:.3f}"
        rate = "n/a" if cost is None else f"{cost:.3f}"
        detail = row["reason"] or row["kind"]
        typer.echo(
            f"{row['name']} {row['status']} | {row['future_samples']} | {prep} | {rate} | {detail}",
        )
    typer.echo(f"Diagnostic only. Open {output / 'index.html'}")
