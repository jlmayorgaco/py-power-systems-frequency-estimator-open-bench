"""Print event-window scores from a small local Monte Carlo experiment."""

import argparse
import csv
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from openfreqbench.core.registry import ScenarioRegistry
from openfreqbench.io.paired_export import score_rows
from openfreqbench.io.trace_store import trace_arrays
from openfreqbench.runners.paired import registered_method, run_registered_pairs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--library",
        type=Path,
        help="Trusted local OpenFreqBench kernel library",
    )
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument(
        "--workers",
        type=int,
        help="Opt in to bounded IBR batches with the native library",
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        help="New folder for scores and the first trace",
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("Expected a positive number of runs")
    if args.workers is not None and (not args.library or args.workers < 1):
        parser.error("--workers requires a positive count and --library")
    factory = registered_method
    if args.library:
        from openfreqbench.adapters.native import NativeBackend

        factory = NativeBackend(args.library)
    scenario = ScenarioRegistry.build("IBR_Fault_v1", {"duration_s": 1.6})
    if args.workers is not None:
        from openfreqbench.runners.ibr_parallel import run_native_ibr

        pairs = run_native_ibr(
            scenario,
            factory,
            master_seed=42,
            n_runs=args.runs,
            workers=args.workers,
        )
    else:
        pairs = run_registered_pairs(
            scenario,
            ["ZeroCrossing", "EKF_Freq"],
            master_seed=42,
            n_runs=args.runs,
            method_factory=factory,
        )
    folder = args.bundle
    if folder is None:
        write_trials(pairs, sys.stdout, None)
        return
    folder.mkdir(parents=True, exist_ok=False)
    with (folder / "windows.csv").open("x", newline="", encoding="utf-8") as stream:
        seeds = write_trials(pairs, stream, folder)
    params = asdict(scenario)
    params.pop("seed")
    manifest = {
        "schema": "paired-ibr-demo-v1",
        "scenario": scenario.scenario_id,
        "parameters": params,
        "master_seed": 42,
        "workers_requested": args.workers,
        "seeds": seeds,
        "library_sha256": (
            sha256(args.library.read_bytes()).hexdigest() if args.library else None
        ),
        "files": {
            name: sha256((folder / name).read_bytes()).hexdigest()
            for name in ("windows.csv", "first.npz")
        },
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )


def write_trials(pairs, stream, folder):
    seeds = []
    writer = None
    for trial in pairs:
        if folder is not None and not seeds:
            np.savez_compressed(folder / "first.npz", **trace_arrays(trial))
        seeds.append(trial.case.seed)
        for row in score_rows(trial):
            if writer is None:
                writer = csv.DictWriter(
                    stream,
                    fieldnames=list(row),
                    lineterminator="\n",
                )
                writer.writeheader()
            writer.writerow(row)
    return seeds


if __name__ == "__main__":
    main()
