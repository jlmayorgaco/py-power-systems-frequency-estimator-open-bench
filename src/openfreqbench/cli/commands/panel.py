"""Reproduce the paired 16-method study or evaluate a new candidate on saved inputs."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from openfreqbench.io.panel import verify_panel
from openfreqbench.runners.panel import run_panel
from openfreqbench.runners.panel_candidate import compare_candidate, verify_candidate
from openfreqbench.runners.panel_report import report_panel, verify_report

panel_app = typer.Typer(
    help="Paired 16-method, 40-condition study and five additional controls.",
    no_args_is_help=True,
)
Expected = Annotated[
    str | None,
    typer.Option("--expected-sha256", help="Externally retained evidence digest."),
]


@contextmanager
def _checked() -> Iterator[None]:
    try:
        yield
    except typer.Exit:
        raise
    except (OSError, ValueError, ImportError, RuntimeError, KeyError, TypeError) as exc:
        typer.echo(f"Panel error: {exc}", err=True)
        raise typer.Exit(1) from exc


def _status(digest: str, failures: int) -> None:
    typer.echo(f"Evidence SHA-256 {digest}")
    if failures:
        typer.echo(
            f"{failures} failed predictions retained. Inspect scores.csv before interpreting effects.",
            err=True,
        )
        raise typer.Exit(3)


@panel_app.command("run")
def run_cmd(
    p03: Annotated[
        Path,
        typer.Option(
            "--p03",
            help="Trusted local paper-P03 Git checkout with revision 1f0a2499.",
        ),
    ],
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="New evidence directory, or the same one to resume.",
        ),
    ] = Path("campaign"),
    workers: Annotated[int, typer.Option(min=1, max=16)] = 4,
) -> None:
    """Run 60 paired blocks, resume verified records, and build the offline report."""
    with _checked():
        run_panel(p03, output, workers)
        report = output / "report"
        summary = (
            verify_report(output, report)
            if report.exists()
            else report_panel(output, report)
        )
        typer.echo(f"Report {report/'index.html'}")
        _status(summary["evidence_sha256"], summary["method_failures"])


@panel_app.command("report")
def report_cmd(
    evidence: Path,
    output: Annotated[Path, typer.Option("--output", "-o")],
    expected_sha256: Expected = None,
) -> None:
    """Regenerate all tables, paired intervals and vector figures in a new folder."""
    with _checked():
        summary = report_panel(evidence, output, expected_sha256)
        typer.echo(f"Report {output/'index.html'}")
        _status(summary["evidence_sha256"], summary["method_failures"])


@panel_app.command("verify")
def verify_cmd(
    evidence: Path,
    report: Annotated[
        Path | None,
        typer.Option("--report", help="Also recompute the tables and HTML."),
    ] = None,
    expected_sha256: Expected = None,
) -> None:
    """Verify observations and prediction integrity without loading an estimator."""
    with _checked():
        if report is not None:
            summary = verify_report(evidence, report, expected_sha256)
            typer.echo(
                "Recomputed tables and HTML. Figure checksums match the local manifest.",
            )
            _status(summary["evidence_sha256"], summary["method_failures"])
        else:
            _status(*verify_panel(evidence, expected_sha256))


@panel_app.command("compare")
def compare_cmd(
    method: Annotated[
        Path,
        typer.Argument(help="Trusted Python file. Runs with your user permissions."),
    ],
    evidence: Path,
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("candidate-results"),
    expected_sha256: Expected = None,
) -> None:
    """Compare a trusted candidate with all 16 stored controls on 2,400 observations."""
    with _checked():
        failed = compare_candidate(method, evidence, output, expected_sha256)
        typer.echo(f"Candidate report {output/'index.html'}")
        if failed:
            typer.echo(
                f"{failed} incomplete records retained. See support.csv.",
                err=True,
            )
            raise typer.Exit(3)


@panel_app.command("verify-candidate")
def verify_candidate_cmd(
    result: Path,
    campaign: Path,
    expected_sha256: Annotated[str, typer.Option("--expected-sha256")],
    candidate_sha256: Annotated[
        str | None,
        typer.Option("--candidate-sha256", help="Externally retained manifest digest."),
    ] = None,
) -> None:
    """Recompute a candidate report without loading its Python implementation."""
    with _checked():
        summary = verify_candidate(result, campaign, expected_sha256, candidate_sha256)
        typer.echo(
            f"Verified {summary['window_scores']} window scores. "
            f"Failed trials: {summary['failed_trials']}; "
            f"candidate exceptions: {summary['candidate_exceptions']}; "
            f"control failure trials: {summary['control_failure_trials']}. "
            f"Manifest SHA-256 {summary['manifest_sha256']}",
        )
        if summary["failed_trials"]:
            raise typer.Exit(3)


@panel_app.command("audit")
def audit_cmd(
    p03: Annotated[
        Path,
        typer.Option("--p03", help="Trusted P03 checkout at 1f0a2499."),
    ],
    output: Annotated[Path, typer.Option("--output", "-o", help="New directory.")],
) -> None:
    """Compare default registry/P03 outputs separately from the historical study."""
    from openfreqbench.reports.control_audit import render_audit
    from openfreqbench.runners.control_audit import run_audit

    with _checked():
        failures = run_audit(p03, output)
        render_audit(output)
        typer.echo(f"Audit {output / 'index.html'}")
        if failures:
            typer.echo(f"Incomplete pairs: {failures}. See audit.json.", err=True)
            raise typer.Exit(3)
