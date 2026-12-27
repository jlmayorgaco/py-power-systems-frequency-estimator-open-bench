"""Analyze legacy suite reports without mixing scenarios in rankings."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Annotated, Any

from rich.console import Console
from rich.table import Table
import typer

console = Console()


def _number(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float("nan")
    return result if math.isfinite(result) else float("nan")


def _metric_stats(value: Any) -> tuple[float, float, int]:
    if isinstance(value, dict):
        count = _number(value.get("n_valid", value.get("n", 0)))
        return (
            _number(value.get("mean")),
            _number(value.get("std")),
            int(count) if math.isfinite(count) else 0,
        )
    return _number(value), float("nan"), 0


def _read_report(path: Path, metric: str) -> tuple[str, str, float, float, float, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("report must be an object")
    # Modern reports carry identity and nested statistics. Older reports may
    # contain only the statistics, with identity encoded in the directory.
    stats = data.get("aggregated", data)
    if not isinstance(stats, dict):
        raise ValueError("aggregated metrics must be an object")
    scenario = (
        data.get("scenario_entry")  # a scenario repeated with other parameters
        or data.get("scenario_id")
        or path.parent.parent.name
    )
    method = data.get("method_id") or path.parent.name
    value, std, n = _metric_stats(stats.get(metric))
    tps, _, _ = _metric_stats(stats.get("TIME_PER_SAMPLE_US"))
    return str(scenario), str(method), value, std, tps, n


def _display(value: float, precision: int = 6) -> str:
    return f"{value:.{precision}f}" if math.isfinite(value) else "n/a"


def analyze_cmd(
    artifacts_dir: Annotated[
        Path,
        typer.Argument(help="Artifacts directory to analyze."),
    ] = Path("artifacts"),
    metric: Annotated[
        str,
        typer.Option("--metric", "-m", help="Primary metric to rank by."),
    ] = "RMSE_HZ",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Write Markdown report to this file."),
    ] = None,
    maximize: Annotated[
        bool,
        typer.Option("--maximize", help="Rank larger values first."),
    ] = False,
) -> None:
    """Analyze reports and rank methods separately within each scenario."""
    root = Path(artifacts_dir)
    if not root.is_dir():
        console.print(f"[red]No artifacts directory:[/red] {root.resolve()}")
        raise typer.Exit(code=1)

    reports = sorted(root.rglob("*_report.json"))
    if not reports:
        console.print(
            f"[yellow]No report.json files found in {root.resolve()}[/yellow]",
        )
        raise typer.Exit(code=0)

    rows = []
    for path in reports:
        try:
            rows.append(_read_report(path, metric))
        except (OSError, ValueError, TypeError) as exc:
            console.print(f"[yellow]Cannot read report[/yellow] {path}: {exc}")
    if not rows:
        console.print("[red]No readable reports found.[/red]")
        raise typer.Exit(code=1)

    sign = -1 if maximize else 1
    rows.sort(
        key=lambda row: (
            row[0],
            not math.isfinite(row[2]),
            sign * row[2] if math.isfinite(row[2]) else 0,
            row[1],
        ),
    )
    table = Table(
        "Rank",
        "Scenario",
        "Estimator",
        f"{metric} mean",
        f"{metric} std",
        "us/sample",
        "n",
        title=f"Ranking by {metric} within each scenario",
    )
    lines = [
        f"# Analysis -- {metric}\n\n",
        f"Artifacts: `{root.resolve()}`\n\n",
        f"| Rank | Scenario | Estimator | {metric} mean | {metric} std | us/sample | n |\n",
        "|------|----------|-----------|--------------|-------------|-----------|---|\n",
    ]
    previous = None
    rank = 0
    for scenario, method, value, std, tps, n in rows:
        rank = rank + 1 if scenario == previous else 1
        previous = scenario
        if not math.isfinite(value):
            console.print(
                f"[yellow]No finite {metric} for {scenario} / {method}[/yellow]",
            )
        cells = (
            str(rank) if math.isfinite(value) else "n/a",
            scenario,
            method,
            _display(value),
            _display(std),
            _display(tps, 2),
            str(n),
        )
        table.add_row(*cells)
        lines.append("| " + " | ".join(cells) + " |\n")
    console.print(table)
    if output:
        output.write_text("".join(lines), encoding="utf-8")
        console.print(f"[green]Report written:[/green] {output.resolve()}")
