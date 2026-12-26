"""Rebuild publication exports from independently pinned evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer


def candidate_report_cmd(
    result: Path,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="Separate publication folder."),
    ],
    expected_sha256: Annotated[
        str,
        typer.Option(
            "--expected-sha256",
            help="Manifest SHA-256 printed by benchmark or panel verify-candidate. Retain it separately.",
        ),
    ],
    campaign: Annotated[
        Path | None,
        typer.Option(
            "--campaign",
            help="Paired panel only. Original campaign directory.",
        ),
    ] = None,
    campaign_sha256: Annotated[
        str | None,
        typer.Option(
            "--campaign-sha256",
            help="Independent digest of the entire paired campaign.",
        ),
    ] = None,
    check: Annotated[
        bool,
        typer.Option(
            "--check",
            help="Rebuild and compare every output without overwriting it.",
        ),
    ] = False,
) -> None:
    """Export a research-v1 or paired-panel report without importing estimator code."""
    from openfreqbench.runners.candidate_report import candidate_report

    try:
        receipt = candidate_report(
            result,
            expected_sha256,
            output,
            campaign=campaign,
            campaign_sha256=campaign_sha256,
            check=check,
        )
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, IndexError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(receipt, sort_keys=True, allow_nan=False))
