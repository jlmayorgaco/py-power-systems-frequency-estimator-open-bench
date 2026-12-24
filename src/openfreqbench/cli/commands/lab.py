"""Portable lab exports and read-only verification for trusted research methods."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.application.research import Row
from openfreqbench.io.lab import read_lab
from openfreqbench.runners.lab import reproduce_lab, run_lab

lab_app = typer.Typer(
    help="Package, rescore or reproduce a synthetic research-v1 experiment.",
    no_args_is_help=True,
)
Modules = Annotated[
    list[Path] | None,
    typer.Option(
        "--module",
        help="Hash a local helper file. Repeat in declared order.",
    ),
]
Weights = Annotated[
    list[Path] | None,
    typer.Option(
        "--weight",
        help="Hash a local weight file. Repeat in declared order.",
    ),
]


@contextmanager
def _checked() -> Iterator[None]:
    try:
        yield
    except typer.Exit:
        raise
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, IndexError) as exc:
        raise typer.BadParameter(str(exc)) from exc


def _emit(result: Row) -> None:
    typer.echo(json.dumps(result, sort_keys=True, allow_nan=False))
    if result["failed_trials"]:
        raise typer.Exit(3)


@lab_app.command("run")
def run_cmd(
    method: Path,
    output: Annotated[Path, typer.Option("--output", "-o")],
    trials: Annotated[int, typer.Option(min=1, max=1000)] = 60,
    seed: Annotated[int, typer.Option(min=0)] = 41000,
    module: Modules = None,
    weight: Weights = None,
    dependency: Annotated[
        list[str] | None,
        typer.Option("--dependency", help="Extra installed distribution to pin."),
    ] = None,
    license_id: Annotated[
        str,
        typer.Option("--license", help="Candidate license identifier."),
    ] = "NOASSERTION",
) -> None:
    """Execute trusted local code with your permissions. Export synthetic data and hashes."""
    with _checked():
        _emit(
            run_lab(
                method,
                output,
                modules=module or [],
                weights=weight or [],
                dependencies=dependency or [],
                license_id=license_id,
                seed=seed,
                trials=trials,
            ),
        )


@lab_app.command("verify")
def verify_cmd(bundle: Path, expected_sha256: str | None = None) -> None:
    """Verify and rescore saved evidence without executing the candidate."""
    with _checked():
        _, result = read_lab(bundle, expected_sha256)
        _emit(result)


@lab_app.command("reproduce")
def reproduce_cmd(
    bundle: Path,
    method: Path,
    expected_sha256: Annotated[str, typer.Option("--expected-sha256")],
    module: Modules = None,
    weight: Weights = None,
) -> None:
    """Run a separately provided trusted method and compare every saved prediction."""
    with _checked():
        _emit(
            reproduce_lab(
                bundle,
                method,
                expected_sha256,
                modules=module or [],
                weights=weight or [],
            ),
        )
