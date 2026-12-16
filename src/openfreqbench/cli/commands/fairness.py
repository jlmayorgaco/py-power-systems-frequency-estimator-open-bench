"""Evaluate a precomputed summary against an explicit, versioned budget."""

from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from openfreqbench.metrics.fairness import evaluate_fairness, log_compliance
from openfreqbench.scenarios.suite import load_suite


def fairness_cmd(
    suite: Annotated[Path, typer.Option("--suite")],
    summary: Annotated[Path | None, typer.Option("--summary")] = None,
    check_only: Annotated[bool, typer.Option("--check-only")] = False,
    report_compliance: Annotated[bool, typer.Option("--report-compliance")] = False,
) -> None:
    """Validate a suite or evaluate one recorded row per scenario and estimator."""
    try:
        config = load_suite(suite)
        if not config.budgets.model_fields_set.intersection(
            {"window_s", "latency_ms_p95", "rss_peak_mb"},
        ):
            raise ValueError("No explicit budget")
        typer.echo(f"{config.name} | {config.sha256}")
        if check_only:
            return
        if summary is None:
            raise ValueError("Provide --summary or use --check-only")
        data = pd.read_csv(summary)
        if (
            not {"estimator", "scenario"} <= set(data)
            or data[["estimator", "scenario"]].isna().any().any()
        ):
            raise ValueError("Expected estimator and scenario identities")
        scenarios = {item.id for item in config.scenarios}
        if (
            set(data["scenario"]) != scenarios
            or data.duplicated(["estimator", "scenario"]).any()
        ):
            raise ValueError("Expected one row per estimator and declared scenario")
        if len(data) != len(scenarios) * data["estimator"].nunique():
            raise ValueError("Incomplete estimator/scenario matrix")
        result = evaluate_fairness(data, config.budgets)
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    log_compliance(result)
    if report_compliance:
        typer.echo(result.details.to_string(index=False))
    typer.echo("PASS" if result.passed else "FAIL")
    if not result.passed:
        raise typer.Exit(1)
