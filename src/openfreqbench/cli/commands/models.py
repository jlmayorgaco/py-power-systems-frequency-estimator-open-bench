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
    typer.echo("Accuracy eligibility | reasons")
    for row in result["models"]:
        check = row["qualification"]
        codes = ", ".join(reason["code"] for reason in check["reasons"])
        typer.echo(f"{row['name']} {check['status']} | {codes or 'none'}")
    for row in result["models"]:
        for item in row["failures"]:
            typer.echo(
                f"Failure {row['name']} | {item['stage']} | {item['type']}: {item['message']}",
            )
    typer.echo("Memory | parameter bytes | fit peak bytes | stream peak bytes")
    for row in result["models"]:
        memory = row["memory"] or {}
        keys = ("parameter_bytes", "fit_peak_bytes", "stream_peak_bytes")
        values = ("n/a" if memory.get(k) is None else str(memory[k]) for k in keys)
        typer.echo(f"{row['name']} | " + " | ".join(values))
    typer.echo("Held-out tones, diagnostic | split | valid | RMSE mHz | max mHz")
    for row in result["models"]:
        for name, score in (row["heldout"] or {}).items():
            errors = (
                "n/a" if score[k] is None else f"{1e3 * score[k]:.3f}"
                for k in ("rmse_hz", "max_abs_hz")
            )
            typer.echo(
                f"{row['name']} | {name} | {score['valid']}/{score['traces']} | "
                + " | ".join(errors),
            )
    typer.echo(f"Diagnostic only. Open {output / 'index.html'}")
