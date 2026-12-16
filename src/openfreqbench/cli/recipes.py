"""Versioned study commands kept separate from the legacy suite interface."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
from pathlib import Path
from typing import Annotated

import typer
import yaml

from openfreqbench.application.identity import digest
from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore

study = typer.Typer(
    help="Plan, run, verify and re-evaluate a paired IBR study.",
    no_args_is_help=True,
)
DEFAULT = Path(__file__).resolve().parents[1] / "recipes" / "paired_ibr.yaml"
Recipe = Annotated[
    Path | None,
    typer.Argument(help="YAML recipe. Defaults to the packaged IBR study."),
]
Library = Annotated[
    Path | None,
    typer.Option(
        "--library",
        envvar="OFB_NATIVE_LIBRARY",
        help="Trusted C++ library path.",
    ),
]
Engine = Annotated[str | None, typer.Option("--engine", help="auto, python or native.")]
Workers = Annotated[
    int | None,
    typer.Option("--workers", min=1, help="Maximum CPU workers for native batches."),
]
Runs = Annotated[
    int | None,
    typer.Option("--runs", min=1, help="Override the realization count."),
]
Output = Annotated[
    Path | None,
    typer.Option("--output", "-o", help="New study directory."),
]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        yaml.YAMLError,
    ) as exc:
        typer.echo(f"Study error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


@study.command("init")
def init(path: Annotated[Path, typer.Argument()] = Path("paired_ibr.yaml")) -> None:
    """Write a starter recipe without overwriting existing work."""
    with _errors(), path.open("x", encoding="utf-8") as stream:
        stream.write(DEFAULT.read_text(encoding="utf-8"))
    typer.echo(str(path))


@study.command("plan")
def preview(
    recipe: Recipe = None,
    output: Output = None,
    library: Library = None,
    engine: Engine = None,
    workers: Workers = None,
    runs: Runs = None,
) -> None:
    """Print the complete effective plan as JSON without generating any signals."""
    with _errors():
        spec = load_recipe(
            recipe or DEFAULT,
            library=library,
            engine=engine,
            workers=workers,
            runs=runs,
        )
        target = output or Path("artifacts") / spec.experiment_id
        plan = spec.to_dict()
        typer.echo(
            json.dumps(
                {
                    **plan,
                    "plan_sha256": digest(plan),
                    "output": str(target),
                    "output_exists": target.exists(),
                },
                allow_nan=False,
                indent=2,
            ),
        )


@study.command("run")
def execute(
    recipe: Recipe = None,
    output: Output = None,
    library: Library = None,
    engine: Engine = None,
    workers: Workers = None,
    runs: Runs = None,
    profiles: Annotated[
        bool,
        typer.Option(
            "--profiles",
            help="Write run.json and tte_summary.json, with timings per realization.",
        ),
    ] = False,
) -> None:
    """Run a paired study locally and write complete traces, plots and an offline report."""
    from openfreqbench.runners.study import run_study

    with _errors():
        spec = load_recipe(
            recipe or DEFAULT,
            library=library,
            engine=engine,
            workers=workers,
            runs=runs,
        )
        target = output or Path("artifacts") / spec.experiment_id
        typer.echo(
            f"{spec.experiment_id} | {spec.engine} | {spec.workers} workers | {spec.evaluations} evaluations",
        )
        path = run_study(spec, target, library=library, profiles=profiles)
        typer.echo(f"{spec.rows} scores | {path}")


@study.command("verify")
def verify(folder: Path) -> None:
    """Check stored identities, arrays, checksums and the original report."""
    from openfreqbench.reports.study import verify_report

    with _errors():
        store = DirectoryTraceStore(folder / "evidence")
        count = store.verify()
        verify_report(folder / "report", store.metadata()["plan_sha256"])
        typer.echo(f"Verified {count} trials and original report")


@study.command("report")
def report(
    folder: Path,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New directory for regenerated evidence."),
    ],
    window_ms: Annotated[
        int | None,
        typer.Option("--window-ms", min=1, help="Replace the middle window width."),
    ] = None,
) -> None:
    """Recompute metrics and figures from saved predictions without a simulation."""
    from openfreqbench.reports.study import make_report

    with _errors():
        store = DirectoryTraceStore(folder / "evidence")
        typer.echo(str(make_report(store, output, window_ms=window_ms)))


@study.command("export")
def export_report(
    folder: Path,
    output: Annotated[Path, typer.Option("--output", "-o")],
    ieee: Annotated[
        bool,
        typer.Option("--ieee", help="Include PDF, SVG figures and LaTeX tables."),
    ] = False,
    width_mm: Annotated[float, typer.Option("--width-mm", min=60, max=220)] = 88.9,
) -> None:
    """Build a standalone HTML report and optional manuscript files from verified traces."""
    from openfreqbench.io.trace_store import new_directory
    from openfreqbench.reports.html_report import from_store, render_html
    from openfreqbench.reports.ieee_export import export_ieee

    with _errors(), new_directory(output) as stage:
        model = from_store(DirectoryTraceStore(folder / "evidence"))
        render_html(model, stage / "index.html")
        if ieee:
            export_ieee(model, stage / "ieee", width_mm=width_mm)
    typer.echo(str(output / "index.html"))


@study.command("bundle")
def bundle(
    folder: Path,
    output: Annotated[Path, typer.Option("--output", "-o")],
) -> None:
    """Create a private transport directory with synthetic evidence only."""
    from openfreqbench.reports.reproduction_bundle import create_bundle

    with _errors():
        typer.echo(str(create_bundle(folder, output)))


@study.command("verify-bundle")
def check_bundle(folder: Path) -> None:
    """Verify portable evidence, including every copied trace."""
    from openfreqbench.reports.reproduction_bundle import verify_bundle

    with _errors():
        typer.echo(f"Verified {verify_bundle(folder)} private trials")


@study.command("inputs")
def inputs(
    folder: Path,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New directory of input CSVs."),
    ],
) -> None:
    """Export time, measured voltage and signal hashes for external estimators."""
    from openfreqbench.runners.external import export_inputs

    with _errors():
        export_inputs(folder, output)
        typer.echo(str(output))


@study.command("compare")
def compare(
    folder: Path,
    predictions: Annotated[
        Path,
        typer.Option("--predictions", help="One CSV per seed."),
    ],
    method: Annotated[
        str,
        typer.Option("--method", help="Candidate name and version."),
    ],
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New comparison directory."),
    ],
) -> None:
    """Compare offline frequency predictions with both saved study baselines."""
    from openfreqbench.runners.external import compare_csv

    with _errors():
        typer.echo(str(compare_csv(folder, predictions, method, output)))


@study.command("tables")
def tables(
    folder: Path,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="New directory for tables."),
    ],
    parquet: Annotated[
        bool,
        typer.Option("--parquet", help="Include Parquet sample and summary tables."),
    ] = False,
    xlsx: Annotated[
        bool,
        typer.Option("--xlsx", help="Include an Excel summary workbook."),
    ] = False,
) -> None:
    """Export saved evidence as CSV, optionally with Parquet and Excel tables."""
    from openfreqbench.reports.tabular import export_tables

    with _errors():
        try:
            paths = export_tables(
                DirectoryTraceStore(folder / "evidence"),
                output,
                parquet=parquet,
                xlsx=xlsx,
                run_file=(
                    folder / "run.json" if (folder / "run.json").is_file() else None
                ),
            )
        except (ImportError, RuntimeError) as error:
            raise ValueError(str(error)) from error
        typer.echo(str(paths.output_dir))
