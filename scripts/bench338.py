"""Pack trusted synthetic P03 signals and independent grading arrays for Chromium."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from openfreqbench.application.panel_protocol import (
    MODULES,
    checkpoint_id,
    file_sha,
    fingerprint,
)
from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, PRIMARY
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)

METHODS = ("prony", "koopman", "esprit")


def pack(root, expected, output):
    digest, failures, traces = verified_inventory(root, expected)
    if failures != 2:
        raise ValueError("Unexpected historical exceptions")
    profile = fingerprint(read_plan(root))
    runtime = read_runtime(root)
    if fingerprint([profile, runtime, traces]) != digest:
        raise ValueError("Changed panel metadata")
    identity = checkpoint_id(profile, runtime)
    output.mkdir(exist_ok=False, parents=True)
    files = []
    for block in range(BLOCKS):
        path = output / f"block-{block:02}.bin"
        records = []
        with path.open("xb") as stream:
            for case in CONDITIONS:
                trial = read_record(root, case, block, identity)
                if trial.trace_sha256 != traces[f"{case}-{block:02}"]:
                    raise ValueError("Changed panel input")
                records.append(
                    dict(case=case, n=len(trial.voltage), input=trial.input_sha256),
                )
                np.asarray(trial.voltage, dtype="<f8").tofile(stream)
                for name in METHODS:
                    np.asarray(
                        trial.predictions[MODULES.index(name)],
                        dtype="<f8",
                    ).tofile(stream)
        files.append(dict(block=block, records=records, sha256=file_sha(path)))
    data = dict(
        schema="subspace338-v1",
        baseline=digest,
        primary=list(PRIMARY),
        methods=METHODS,
        files=files,
    )
    (output / "inputs.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    pack(args.baseline, args.expected_sha256, args.output)
