"""Export paired effects from a saved local study."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.io.trace_store import DirectoryTraceStore
from openfreqbench.reports.paired_effects import export_paired_effects, paired_effects


def compare_cmd(
    study: Path,
    baseline: Annotated[str, typer.Option("--baseline")],
    candidate: Annotated[str, typer.Option("--candidate")],
    output: Annotated[Path, typer.Option("--output", "-o")],
    seed: Annotated[int, typer.Option("--seed", min=0)] = 42,
    resamples: Annotated[int, typer.Option("--resamples", min=1)] = 2000,
    confidence: Annotated[float, typer.Option("--confidence")] = 0.95,
) -> None:
    """Compare candidate minus baseline RMSE using verified saved predictions."""
    evidence = study / "evidence" if (study / "evidence").is_dir() else study
    try:
        result = paired_effects(
            DirectoryTraceStore(evidence),
            baseline,
            candidate,
            seed=seed,
            resamples=resamples,
            confidence=confidence,
        )
        path = export_paired_effects(result, output)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(str(path))
