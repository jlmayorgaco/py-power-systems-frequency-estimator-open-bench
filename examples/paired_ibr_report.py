"""Render saved IBR pilot data without importing the simulator or estimators."""

import argparse
import csv
import json
from pathlib import Path

from openfreqbench.plotting.ibr import draw as draw
from openfreqbench.reports.ibr import read_bundle, render_report
from openfreqbench.stats.ibr import summarize as summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    params, trace, summary = read_bundle(args.folder)
    with (args.folder / "windows.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    render_report(
        args.folder,
        params=params,
        trace=trace,
        rows=rows,
        seeds=json.loads((args.folder / "manifest.json").read_text(encoding="utf-8"))[
            "seeds"
        ],
        provenance={"experiment_id": "Legacy pilot", "backend": "See saved scores"},
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
