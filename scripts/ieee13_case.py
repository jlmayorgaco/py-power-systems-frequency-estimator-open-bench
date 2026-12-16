"""Fetch exact DSS-Extensions input files and verify the solved 13-node snapshots."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import time
from urllib.request import urlopen

import numpy as np
import pandas as pd

from openfreqbench.io.trace_store import new_directory
from openfreqbench.scenarios.opendss import run_ieee13_regtap
from openfreqbench.scenarios.opendss.ieee13_regtap import replay_tap

FIXTURE = Path(__file__).resolve().parents[1] / "assets" / "opendss" / "ieee13"
ROOT = "Version8/Distrib/IEEETestCases/13Bus"


def acquire(name, digest, revision):
    if (
        not (
            name == "License.txt" or name.startswith("Version8/Distrib/IEEETestCases/")
        )
        or ".." in Path(name).parts
        or "\\" in name
    ):
        raise ValueError("Invalid upstream input path")
    for retry in range(3):
        try:
            with urlopen(
                f"https://raw.githubusercontent.com/dss-extensions/electricdss-tst/{revision}/{name}",
                timeout=15,
            ) as stream:
                content = stream.read(128 * 1024)
            break
        except OSError:
            if retry == 2:
                raise
            time.sleep(2**retry)
    if sha256(content).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {name}")
    return content


def run(output: Path) -> None:
    case = json.loads((FIXTURE / "case.json").read_text(encoding="utf-8"))
    with new_directory(output) as stage:
        source = stage / "source"
        for name, digest in case["files"].items():
            content = acquire(name, digest, case["revision"])
            destination = source / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
        frame, truth = run_ieee13_regtap(
            source / ROOT / "IEEE13Nodeckt.dss",
            case["transformer"],
            case["bus"],
            *case["tap_ratios"],
            winding=case["winding"],
        )
        expected = pd.read_csv(FIXTURE / "reference.csv", dtype={"bus": str})
        pd.testing.assert_frame_equal(
            frame,
            expected,
            check_exact=False,
            atol=1e-4,
            rtol=0,
        )
        samples, reference = replay_tap(frame, event_s=case["event_s"])
        if np.count_nonzero(reference["event"]) != 1:
            raise ValueError("Expected a single synthetic event")
        frame.to_csv(stage / "snapshots.csv", index=False)
        truth.to_csv(stage / "tap_states.csv", index=False)
        reference.assign(voltage_pu=samples).to_csv(
            stage / "synthetic_replay.csv",
            index=False,
        )
        (stage / "provenance.json").write_text(
            json.dumps(case, indent=2),
            encoding="utf-8",
        )
    print(f"Verified both 13-node snapshots and synthetic replay at {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
