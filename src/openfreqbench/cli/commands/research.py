"""Command surface for a trusted single-file method, with a separate read-only verifier."""

from __future__ import annotations

from collections import Counter
from importlib.resources import files
import json
from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.application.research import Row
from openfreqbench.cli.commands.research_preflight import (
    check_method,
    verified_diagnostics,
)
from openfreqbench.io.research import verify_benchmark
from openfreqbench.runners.research import benchmark


def new_method_cmd(
    destination: Annotated[Path, typer.Argument(help="New Python file.")] = Path(
        "method.py",
    ),
) -> None:
    """Create a streaming example in a new file. Existing files are never overwritten."""
    if destination.suffix.lower() != ".py":
        raise typer.BadParameter("Choose a new .py file")
    source = (
        files("openfreqbench") / "cli" / "templates" / "research_method.py.jinja"
    ).read_bytes()
    try:
        with destination.open("xb") as stream:
            stream.write(source)
    except OSError as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(
        f'Created {destination}. Try ofb check-method "{destination}" then ofb benchmark "{destination}" --trials 2 -o demo',
    )


def check_method_cmd(
    method: Annotated[Path, typer.Argument(help="Trusted local Python source.")],
) -> None:
    """Run a short local contract and reset check on a trusted method."""
    try:
        result = check_method(method)
    except (Exception, SystemExit) as exc:
        typer.echo(f"Method check failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(json.dumps(result, sort_keys=True))


def _describe(output: Path, checksum: str, summary: list[Row]) -> None:
    counts = Counter(r["status"] for r in summary)
    typer.echo(f"Window comparisons {json.dumps(counts,sort_keys=True)}")
    if counts["withheld"] == len(summary):
        typer.echo(
            "All effects withheld. Check shared coverage and failures in scores.csv.",
            err=True,
        )
    typer.echo(f"Manifest SHA-256 {checksum}")
    typer.echo(f"Report {output/'index.html'}")


def benchmark_cmd(
    method: Annotated[
        Path,
        typer.Argument(
            help="Trusted local Python source. Executes with your user permissions.",
        ),
    ],
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New local results directory."),
    ] = Path("benchmark-results"),
    trials: Annotated[
        int,
        typer.Option(
            min=1,
            max=1000,
            help="Trials per condition. Fewer than 60 disables intervals.",
        ),
    ] = 60,
    seed: Annotated[int, typer.Option(min=0, help="First paired seed.")] = 41000,
    workers: Annotated[
        int,
        typer.Option(min=1, max=16, help="Local worker processes."),
    ] = 1,
) -> None:
    """Compare your estimator to two controls on five synthetic conditions."""

    def progress(done: int, total: int) -> None:
        if done == 1 or done == total or done % max(total // 10, 1) == 0:
            typer.echo(f"Recorded {done}/{total} paired inputs", err=True)

    try:
        checksum, summary, failures = benchmark(
            method,
            output,
            trials=trials,
            seed=seed,
            workers=workers,
            progress=progress,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    _describe(output, checksum, summary)
    if failures:
        typer.echo(
            f"Candidate failed on {failures} inputs. See scores.csv for the affected windows.",
            err=True,
        )
        raise typer.Exit(1)


def verify_benchmark_cmd(
    output: Path,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print machine-readable diagnostics."),
    ] = False,
    expected_sha256: Annotated[
        str | None,
        typer.Option(
            "--expected-sha256",
            help="Manifest digest retained outside the report.",
        ),
    ] = None,
) -> None:
    """Verify a local report and rescore its saved arrays without running candidate code."""
    try:
        checksum, summary = verify_benchmark(output, expected_sha256=expected_sha256)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        if as_json:
            typer.echo(
                json.dumps(
                    {
                        "integrity": {"status": "failed", "reason": str(exc)},
                        "candidate_execution": {
                            "status": "not_reexecuted",
                            "reexecuted": False,
                        },
                        "statistical_support": {"status": "unknown"},
                    },
                    sort_keys=True,
                ),
            )
            raise typer.Exit(1) from exc
        raise typer.BadParameter(str(exc)) from exc
    if as_json:
        typer.echo(
            json.dumps(verified_diagnostics(output, checksum, summary), sort_keys=True),
        )
        return
    typer.echo("Verified file hashes, planned inputs and recomputed scores.")
    _describe(output, checksum, summary)
