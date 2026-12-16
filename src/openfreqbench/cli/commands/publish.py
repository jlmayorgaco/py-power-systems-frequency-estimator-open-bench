"""Prepare an allowlisted metadata preview. This module has no network client."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Annotated, Any

import typer

from openfreqbench.reports.reproduction_bundle import verify_bundle


def preview(metadata: dict[str, Any]) -> dict[str, Any]:
    """Return only validated technical identifiers. Never echo excluded names or values."""
    plan = metadata["configuration"]
    digest = metadata["plan_sha256"]
    runs = plan["runs"]
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Invalid plan identity")
    if type(runs) is not int or not 1 <= runs <= 1000000:
        raise ValueError("Invalid run count")
    if plan["scenario"]["id"] != "IBR_Fault_v1":
        raise ValueError("Only synthetic IBR metadata can be previewed")
    return {
        "dry_run": True,
        "state": "private",
        "included": {
            "study.json": {
                "plan_sha256": digest,
                "scenario": "IBR_Fault_v1",
                "trials": runs,
            },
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
) -> None:
    """Review a private synthetic bundle locally. Upload is unavailable."""
    if not dry_run:
        raise typer.BadParameter("Only --dry-run is supported")
    try:
        verify_bundle(folder)
        data = preview(json.loads((folder / "bundle.json").read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise typer.BadParameter(
            "Bundle rejected. Run study verify-bundle locally.",
        ) from exc
    typer.echo(json.dumps(data, indent=2))
