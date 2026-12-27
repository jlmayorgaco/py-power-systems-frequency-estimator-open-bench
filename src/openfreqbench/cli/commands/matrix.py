"""Plan, execute and verify exploratory registry coverage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.application.matrix import (
    DEFAULT_WEIGHTS,
    Row,
    evaluate_matrix,
    plan_matrix,
)
from openfreqbench.io.matrix import export_matrix, verify_matrix
from openfreqbench.io.trace_store import file_hash
from openfreqbench.metrics.matrix_support import summarize_support

matrix_app = typer.Typer(
    help="Check exploratory registry coverage. One trial cannot establish rankings.",
    no_args_is_help=True,
)
Methods = Annotated[
    list[str] | None,
    typer.Option(
        "--method",
        help="Method ID. Repeat to select several. Defaults to all.",
    ),
]
Scenarios = Annotated[
    list[str] | None,
    typer.Option(
        "--scenario",
        help="Scenario ID. Repeat to select several. Defaults to all.",
    ),
]
Seed = Annotated[
    int,
    typer.Option(help="First trial seed. Subsequent trials increment it by one."),
]
Trials = Annotated[
    int,
    typer.Option(help="Number of trials per combination.", min=1, max=10000),
]
Freshness = Annotated[
    bool,
    typer.Option(
        "--freshness",
        help="Record output-freshness-v1 states and ages next to each cell.",
    ),
]


def _plan(
    methods: list[str] | None,
    scenarios: list[str] | None,
    seed: int,
    trials: int,
    freshness: bool,
) -> Row:
    try:
        return plan_matrix(
            methods or [],
            scenarios or [],
            seed,
            trials,
            freshness=freshness,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


@matrix_app.command("plan")
def plan_cmd(
    methods: Methods = None,
    scenarios: Scenarios = None,
    seed: Seed = 40123,
    trials: Trials = 1,
    freshness: Freshness = False,
) -> None:
    """Print the resolved JSON plan without loading signals or model weights."""
    plan = _plan(methods, scenarios, seed, trials, freshness)
    typer.echo(json.dumps(plan, indent=2))


def _summary(output: Path, manifest: Row) -> None:
    typer.echo(
        f"Verified {manifest['cells']} cells | {json.dumps(manifest['counts'])} | "
        f"manifest SHA-256 {file_hash(output / 'manifest.json')}",
    )


@matrix_app.command("run")
def run_cmd(
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New results directory."),
    ],
    methods: Methods = None,
    scenarios: Scenarios = None,
    seed: Seed = 40123,
    trials: Trials = 1,
    workers: Annotated[
        int,
        typer.Option(min=1, max=32, help="Parallel scenario workers."),
    ] = 1,
    playback: Annotated[
        Path | None,
        typer.Option(help="Chamorro CSV with time and phase A."),
    ] = None,
    weights: Annotated[Path, typer.Option(help="PI-GRU checkpoint.")] = DEFAULT_WEIGHTS,
    checkpoint: Annotated[
        Path | None,
        typer.Option(
            "--checkpoint-dir",
            help="Local restart directory for this exact plan. Single writer.",
        ),
    ] = None,
    freshness: Freshness = False,
) -> None:
    """Run the selected matrix. Missing resources and failed cells stay in the evidence."""
    plan = _plan(methods, scenarios, seed, trials, freshness)
    try:
        if checkpoint is not None and (
            output.resolve() == checkpoint.resolve()
            or output.resolve() in checkpoint.resolve().parents
            or checkpoint.resolve() in output.resolve().parents
        ):
            raise ValueError("Keep output and checkpoint directories separate")
        if output.exists() or output.is_symlink():
            raise FileExistsError("Output already exists")
        rows = evaluate_matrix(
            plan,
            workers=workers,
            playback=playback,
            weights=weights,
            checkpoint=checkpoint,
        )
        _summary(output, export_matrix(output, plan, rows))
    except (OSError, ValueError, RuntimeError) as exc:
        typer.echo(f"Matrix run failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@matrix_app.command("verify")
def verify_cmd(
    output: Annotated[Path, typer.Argument(help="Matrix results directory.")],
) -> None:
    """Check files, coverage, shared inputs and score support without rerunning models."""
    try:
        _summary(output, verify_matrix(output))
    except (OSError, ValueError) as exc:
        typer.echo(f"Matrix verification failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@matrix_app.command("support")
def support_cmd(
    output: Annotated[Path, typer.Argument(help="Verified matrix results directory.")],
) -> None:
    """Verify and summarize scored and strict planned-method support without rerunning."""
    try:
        verify_matrix(output)
        plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        rows = json.loads((output / "rows.json").read_text(encoding="utf-8"))
        typer.echo(json.dumps(summarize_support(plan, rows), indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        typer.echo(f"Matrix support audit failed: {exc}", err=True)
        raise typer.Exit(1) from exc
