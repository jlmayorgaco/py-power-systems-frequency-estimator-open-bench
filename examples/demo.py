"""Two paired trials, verification and portable outputs in a new directory."""

from __future__ import annotations

import argparse
from pathlib import Path
import time
import webbrowser


def run(output: Path) -> float:
    start = time.perf_counter()
    from openfreqbench.cli.recipes import DEFAULT
    from openfreqbench.io.recipes import load_recipe
    from openfreqbench.io.trace_store import DirectoryTraceStore, new_directory
    from openfreqbench.reports.html_report import from_store, render_html
    from openfreqbench.reports.ieee_export import export_ieee
    from openfreqbench.reports.tabular import export_tables
    from openfreqbench.runners.study import run_study

    plan = load_recipe(DEFAULT, engine="python", runs=2)
    with new_directory(output) as stage:
        run_study(plan, stage / "study", profiles=True)
        store = DirectoryTraceStore(stage / "study" / "evidence")
        if store.verify() != 2:
            raise RuntimeError("Demo requires two verified trials")
        model = from_store(store)
        render_html(model, stage / "index.html")
        export_ieee(model, stage / "ieee", width_mm=180)
        export_tables(
            store,
            stage / "tables",
            xlsx=True,
            parquet=True,
            run_file=stage / "study" / "run.json",
        )
        for item in (
            "index.html",
            "tables/report.xlsx",
            "ieee/report.pdf",
            "tables/summary.parquet",
        ):
            if not (stage / item).stat().st_size:
                raise RuntimeError(f"Empty output: {item}")
    return time.perf_counter() - start


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the local HTML report after successful export.",
    )
    args = parser.parse_args()
    elapsed = run(args.output)
    index = (args.output / "index.html").resolve()
    print(f"{elapsed:.3f} seconds | {index}")
    if args.open:
        webbrowser.open(index.as_uri())
