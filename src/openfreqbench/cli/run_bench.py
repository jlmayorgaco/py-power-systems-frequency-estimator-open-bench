"""Flag-oriented entry point for a strict, versioned study recipe."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Annotated

import typer
import yaml

from openfreqbench._version import __version__
from openfreqbench.application.identity import digest
from openfreqbench.io.recipes import load_recipe

bench = typer.Typer(
    name="run_bench",
    add_completion=False,
    pretty_exceptions_enable=False,
)


@bench.command("completion")
def completion_cmd(
    ctx: typer.Context,
    shell: Annotated[str, typer.Option("--shell")],
) -> None:
    """Print a completion script for bash, zsh or fish."""
    from typer.completion import get_completion_script

    if shell not in ("bash", "zsh", "fish"):
        raise typer.BadParameter("Expected bash, zsh or fish")
    prog = ctx.find_root().info_name or "ofb"
    if prog not in {"ofb", "run_bench", "pyopenfreqbench"}:
        prog = "ofb"
    typer.echo(
        get_completion_script(
            prog_name=prog,
            complete_var=f"_{prog.upper()}_COMPLETE",
            shell=shell,
        ),
    )


@bench.callback(invoke_without_command=True)
def run(
    ctx: typer.Context,
    suite: Annotated[
        Path | None,
        typer.Option("--suite", help="Required paired study YAML."),
    ] = None,
    out: Annotated[Path | None, typer.Option("--out", envvar="PFB_OUT")] = None,
    seed: Annotated[
        int | None,
        typer.Option("--seed", envvar="PFB_SEED", min=0),
    ] = None,
    engine: Annotated[str | None, typer.Option("--engine", envvar="PFB_ENGINE")] = None,
    runs: Annotated[
        int | None,
        typer.Option("--runs", envvar="PFB_RUNS", min=1),
    ] = None,
    workers: Annotated[
        int | None,
        typer.Option("--workers", envvar="PFB_WORKERS", min=1),
    ] = None,
    library: Annotated[
        Path | None,
        typer.Option("--library", envvar="OFB_NATIVE_LIBRARY"),
    ] = None,
    profiles: Annotated[bool, typer.Option("--profiles")] = False,
    verbose: Annotated[int, typer.Option("--verbose", "-v", count=True)] = 0,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    print_config: Annotated[bool, typer.Option("--print-config")] = False,
    check_only: Annotated[
        bool,
        typer.Option(
            "--check-only",
            help="Validate a recipe or a standalone resource budget suite.",
        ),
    ] = False,
    version: Annotated[bool, typer.Option("--version")] = False,
) -> None:
    """Run a local study. Example: run_bench --suite examples/paired_ibr.yaml --profiles"""
    if ctx.invoked_subcommand:
        return
    if version:
        typer.echo(__version__)
        return
    if suite is None:
        raise typer.BadParameter("Provide --suite PATH")
    if sum((dry_run, check_only, print_config)) > 1:
        raise typer.BadParameter("Choose one inspection mode")
    phase = "configuration"
    try:
        if check_only:
            raw = yaml.safe_load(suite.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and "budgets" in raw:
                from openfreqbench.scenarios.suite import load_suite

                budget = load_suite(suite)
                if not budget.budgets.model_fields_set.intersection(
                    {"window_s", "latency_ms_p95", "rss_peak_mb"},
                ):
                    raise ValueError("Expected at least one resource limit")
                typer.echo(f"Validated budget {budget.name} | {budget.sha256}")
                return
        spec = load_recipe(
            suite,
            master_seed=seed,
            engine=engine,
            runs=runs,
            workers=workers,
            library=library,
        )
        output = out or Path("artifacts") / spec.experiment_id
        if check_only:
            typer.echo(f"Validated study {spec.experiment_id}")
            return
        plan = spec.to_dict()
        if dry_run or print_config:
            typer.echo(
                json.dumps(
                    {
                        **plan,
                        "plan_sha256": digest(plan),
                        "output": str(output),
                        "profiles": profiles,
                        "evaluations": spec.evaluations,
                        "output_exists": output.exists(),
                    },
                    indent=2,
                    allow_nan=False,
                ),
            )
            return
        if verbose:
            typer.echo(
                f"{spec.experiment_id} | {spec.engine} | {spec.evaluations} evaluations | {digest(plan)}",
                err=True,
            )
        phase = "execution"
        from rich.console import Console
        from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

        from openfreqbench.runners.study import run_study

        interactive = sys.stderr.isatty() and not os.environ.get("CI")
        terminal = Console(
            stderr=True,
            no_color=not interactive,
            force_terminal=interactive,
        )
        with Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total}"),
            TimeRemainingColumn(),
            console=terminal,
            disable=not interactive,
            transient=True,
        ) as progress:
            tasks = {
                m.id: progress.add_task(m.id, total=len(spec.seeds))
                for m in spec.methods
            }

            def completed(method: str, realization: int) -> None:
                if interactive:
                    progress.advance(tasks[method])
                if verbose:
                    terminal.log(
                        f"{method} | seed={realization} | completed",
                        highlight=False,
                        markup=False,
                    )

            result = run_study(
                spec,
                output,
                library=library,
                profiles=profiles,
                on_evaluation=completed if interactive or verbose else None,
            )
        typer.echo(str(result))
    except Exception as exc:
        if verbose >= 2:
            import traceback

            traceback.print_exc()
        if isinstance(exc, OSError):
            code = 4
        elif isinstance(exc, ValueError | KeyError | TypeError | yaml.YAMLError):
            code = 2 if phase == "configuration" else 3
        elif isinstance(exc, RuntimeError):
            code = 3
        else:
            code = 1
        typer.echo(f"{phase.capitalize()} error: {exc}", err=True)
        raise typer.Exit(code=code) from exc


def main() -> None:
    bench(prog_name="run_bench")


if __name__ == "__main__":
    main()
