"""Single command integration for the local research profile."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from openfreqbench.adapters.research_method import load_method
from openfreqbench.application.research import Row, execute, plan_experiment
from openfreqbench.application.research_types import CASES
from openfreqbench.io.research import seal, tables, write_trial
from openfreqbench.io.trace_store import new_directory, write_json
from openfreqbench.reports.research import render_report


def benchmark(
    method: Path,
    output: Path,
    *,
    seed: int = 41000,
    trials: int = 60,
    workers: int = 1,
    progress: Callable[[int, int], None] | None = None,
) -> tuple[str, list[Row], int]:
    """Create a complete evidence tree atomically. Report failed trials as observations."""
    with new_directory(output) as stage:
        try:
            candidate = load_method(method)
        except (Exception, SystemExit) as exc:
            raise ValueError(
                "Cannot load the trusted Python file. Define either estimate(t_s, v_pu) or create(fs_hz, nominal_hz). Check the file and its dependencies.",
            ) from exc
        plan = plan_experiment(candidate.mode, candidate.sha256, seed, trials)
        write_json(stage / "plan.json", plan)
        (stage / "traces").mkdir()
        failures = 0
        for number, trial in enumerate(execute(plan, candidate, workers), start=1):
            write_trial(stage, trial)
            failures += int(trial.reasons[0] is not None)
            if progress:
                progress(number, len(CASES) * trials)
        rows, summary, example, diagnostics = tables(stage, plan)
        render_report(stage, plan, rows, summary, example, diagnostics)
        checksum = seal(stage, plan)
    return checksum, summary, failures
