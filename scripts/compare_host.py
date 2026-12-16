"""Compare two trusted source checkouts on one runner and identical paired workloads."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from openfreqbench.io.trace_store import new_directory
from openfreqbench.profiling.complexity_regression import compare_tte_summaries

# Launch an isolated interpreter for each checkout. Keep imports, rendering
# and loading outside measured blocks by using the existing study profiler.
RUN = """
import sys
from pathlib import Path
src = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(src))
import openfreqbench
if not Path(openfreqbench.__file__).resolve().is_relative_to(src):
    raise RuntimeError("Requested source was not loaded")
from openfreqbench.io.recipes import load_recipe
from openfreqbench.runners.study import run_study
spec = load_recipe(Path(sys.argv[2]), engine='python', workers=1, runs=int(sys.argv[4]))
run_study(spec, Path(sys.argv[3]), profiles=True)
"""


def aggregate(records):
    if not records:
        raise ValueError("No timing records")
    methods = set(records[0]["methods"])
    if not methods or any(set(r["methods"]) != methods for r in records):
        raise ValueError("Inconsistent method coverage across repetitions")
    output = {
        "schema": "ofb-tte-v1",
        "unit": "one method on one full realization",
        "workers": 1,
        "methods": {},
    }
    for name in sorted(methods):
        group = [item["methods"][name] for item in records]
        if any(
            row["wall_ms"]["status"] != "measured" or row["count"] <= 0 for row in group
        ):
            raise ValueError("Unmeasured timing in comparison")
        n = sum(row["count"] for row in group)
        mean = sum(row["wall_ms"]["mean"] * row["count"] for row in group) / n
        output["methods"][name] = {
            "count": n,
            "wall_ms": {"status": "measured", "mean": mean},
        }
    return output


def benchmark(reference: Path, output: Path, *, pairs: int = 4, runs: int = 12):
    if pairs < 2 or pairs % 2 or runs < 1:
        raise ValueError(
            "Use an even number of paired repetitions and positive run count",
        )
    root = Path(__file__).resolve().parents[1]
    recipe = root / "examples" / "paired_ibr.yaml"
    sources = {"baseline": reference.resolve(), "candidate": root / "src"}
    timings = {name: [] for name in sources}
    profiles = []
    with new_directory(output) as stage:
        for index in range(pairs):
            for label in list(sources)[:: (-1 if index % 2 else 1)]:
                target = stage / f"{index}-{label}"
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-c",
                        RUN,
                        str(sources[label]),
                        str(recipe),
                        str(target.resolve()),
                        str(runs),
                    ],
                    env={
                        **os.environ,
                        "MPLBACKEND": "Agg",
                        "OPENBLAS_NUM_THREADS": "1",
                        "OMP_NUM_THREADS": "1",
                        "MKL_NUM_THREADS": "1",
                    },
                    check=True,
                    timeout=180,
                )
                manifest = json.loads((target / "run.json").read_text(encoding="utf-8"))
                profiles.append(
                    (manifest["suite_sha256"], manifest["realization_seeds"]),
                )
                timings[label].append(
                    json.loads(
                        (target / "tte_summary.json").read_text(encoding="utf-8"),
                    ),
                )
        if any(row != profiles[0] for row in profiles):
            raise ValueError("Different plans or realization schedules")
        summaries = {name: aggregate(values) for name, values in timings.items()}
        for name, summary in summaries.items():
            (stage / f"{name}.json").write_text(
                json.dumps(summary, indent=2, allow_nan=False),
                encoding="utf-8",
            )
        report = compare_tte_summaries(summaries["baseline"], summaries["candidate"])
        report.update(pairs=pairs, runs_per_pair=runs, plan_sha256=profiles[0][0])
        payload = json.dumps(report, indent=2, allow_nan=False)
        (stage / "comparison.json").write_text(payload, encoding="utf-8")
    print(payload)
    return report["passed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-src", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=4)
    parser.add_argument("--runs", type=int, default=12)
    args = parser.parse_args()
    raise SystemExit(
        (
            0
            if benchmark(
                args.reference_src,
                args.output,
                pairs=args.pairs,
                runs=args.runs,
            )
            else 1
        ),
    )
