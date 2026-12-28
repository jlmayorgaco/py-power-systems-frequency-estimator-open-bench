"""
openfreqbench/cli/app.py

Main Typer application — entry point for the `ofb` CLI command.
"""

from __future__ import annotations

from rich.console import Console
import typer

from openfreqbench._version import __version__
from openfreqbench.cli.commands.analyze import analyze_cmd
from openfreqbench.cli.commands.candidate_report import candidate_report_cmd
from openfreqbench.cli.commands.compare import compare_cmd
from openfreqbench.cli.commands.doctor import doctor_cmd
from openfreqbench.cli.commands.emt import emt_cmd
from openfreqbench.cli.commands.event_figure import event_figure_cmd
from openfreqbench.cli.commands.fairness import fairness_cmd
from openfreqbench.cli.commands.iec import iec_cmd
from openfreqbench.cli.commands.lab import lab_app
from openfreqbench.cli.commands.list_items import list_cmd
from openfreqbench.cli.commands.matrix import matrix_app
from openfreqbench.cli.commands.models import models_cmd
from openfreqbench.cli.commands.panel import panel_app
from openfreqbench.cli.commands.pilot import pilot_app
from openfreqbench.cli.commands.pmu import pmu_cmd
from openfreqbench.cli.commands.publish import publish_cmd
from openfreqbench.cli.commands.reference import reference_cmd
from openfreqbench.cli.commands.research import (
    benchmark_cmd,
    check_method_cmd,
    new_method_cmd,
    verify_benchmark_cmd,
)
from openfreqbench.cli.commands.run import run_cmd
from openfreqbench.cli.commands.scaffold import scaffold_cmd
from openfreqbench.cli.commands.smoke import smoke_cmd
from openfreqbench.cli.commands.status import status_cmd
from openfreqbench.cli.recipes import study
from openfreqbench.cli.run_bench import completion_cmd

app = typer.Typer(
    name="ofb",
    help="OpenFreqBench - frequency estimator benchmarking CLI.",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()

app.command("completion")(completion_cmd)
app.command("run")(run_cmd)
app.command("new-method")(new_method_cmd)
app.command("check-method")(check_method_cmd)
app.command("benchmark")(benchmark_cmd)
app.command("candidate-report")(candidate_report_cmd)
app.command("verify-benchmark")(verify_benchmark_cmd)
app.command("event-figure")(event_figure_cmd)
app.command("fairness")(fairness_cmd)
app.command("pmu")(pmu_cmd)
app.command("iec-screen")(iec_cmd)
app.command("ieee13-emt")(emt_cmd)
app.command("reference")(reference_cmd)
app.command("publish")(publish_cmd)
app.command("list")(list_cmd)
app.command("models")(models_cmd)
app.command("compare")(compare_cmd)
app.command("doctor")(doctor_cmd)
app.command("status")(status_cmd)
app.command("scaffold")(scaffold_cmd)
app.command("analyze")(analyze_cmd)
app.command("smoke")(smoke_cmd)
app.add_typer(study, name="study")
app.add_typer(lab_app, name="lab")
app.add_typer(pilot_app, name="pilot")
app.add_typer(matrix_app, name="matrix")
app.add_typer(panel_app, name="panel")


@app.command("version")
def version_cmd() -> None:
    """Print version and exit."""
    console.print(f"openfreqbench {__version__}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
