"""Prepare an allowlisted metadata preview. This module has no network client."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer

from openfreqbench.reports.submission import (
    export_submission,
    public_claim,
    submission_for_bundle,
    verify_submission,
)


def preview(metadata: dict[str, Any]) -> dict[str, Any]:
    """Return only validated technical identifiers. Never echo excluded names or values."""
    return {
        "dry_run": True,
        "state": "private",
        "included": {
            "study.json": public_claim(metadata),
        },
        "excluded": [
            "Trace files and raw observations are private.",
            "Local versions, paths, seeds and free text are outside the public schema.",
            "Unrecognized fields, attachments and identifiers are denied by default.",
        ],
    }


def publish_cmd(
    folder: Path,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Show allowed fields without sending files."),
    ] = False,
    export: Annotated[
        Path | None,
        typer.Option("--export", help="Create a new local JSON claim."),
    ] = None,
    verify: Annotated[
        Path | None,
        typer.Option("--verify", help="Check a local claim against this bundle."),
    ] = None,
) -> None:
    """Review a private synthetic bundle locally. Upload is unavailable."""
    if not dry_run:
        raise typer.BadParameter("Only --dry-run is supported")
    if export is not None and verify is not None:
        raise typer.BadParameter("Choose either --export or --verify")
    try:
        if export is not None:
            data = export_submission(folder, export)
        elif verify is not None:
            verify_submission(folder, verify)
            data = {"verified": True, "scope": "local bundle content"}
        else:
            submission_for_bundle(folder)
            data = preview(
                json.loads((folder / "bundle.json").read_text(encoding="utf-8")),
            )
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise typer.BadParameter(
            "Bundle or local claim rejected. Check the bundle and output file locally.",
        ) from exc
    typer.echo(json.dumps(data, indent=2))
