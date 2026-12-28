"""Fetch exact DSS-Extensions input files and verify the solved 13-node snapshots."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from openfreqbench.io.trace_store import new_directory
from openfreqbench.scenarios.opendss import run_ieee13_regtap
from openfreqbench.scenarios.opendss.ieee13_regtap import replay_tap

FIXTURE = Path(__file__).resolve().parents[1] / "assets" / "opendss" / "ieee13"
ROOT = "Version8/Distrib/IEEETestCases/13Bus"
SHARED_LINE_CODES = "Version8/Distrib/IEEETestCases/IEEELineCodes.DSS"
MAX_INPUT_BYTES = 128 * 1024


def _valid_name(name: str) -> bool:
    if not isinstance(name, str) or not name or "\\" in name:
        return False
    parts = name.split("/")
    if any(
        part in {"", ".", ".."} or re.fullmatch(r"[A-Za-z0-9_.-]+", part) is None
        for part in parts
    ):
        return False
    return (
        name == "License.txt"
        or name == SHARED_LINE_CODES
        or name.startswith(ROOT + "/")
    )


def _temporary_http_error(error: HTTPError) -> bool:
    return error.code in {408, 429} or 500 <= error.code <= 599


def acquire(name: str, digest: str, revision: str) -> bytes:
    if not _valid_name(name):
        raise ValueError("Invalid upstream input path")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
        raise ValueError("Invalid SHA-256 digest")
    if (
        not isinstance(revision, str)
        or re.fullmatch(r"[0-9a-fA-F]{40}", revision) is None
    ):
        raise ValueError("Invalid upstream revision")

    raw_url = f"https://raw.githubusercontent.com/dss-extensions/electricdss-tst/{revision}/{name}"
    api_url = (
        "https://api.github.com/repos/dss-extensions/electricdss-tst/contents/"
        f"{name}?ref={revision}"
    )
    transports = (raw_url, api_url, raw_url)
    for attempt, url in enumerate(transports):
        try:
            headers = {"User-Agent": "OpenFreqBench-IEEE13"}
            if url == api_url:
                headers["Accept"] = "application/vnd.github.raw+json"
            with urlopen(Request(url, headers=headers), timeout=15) as stream:
                content: bytes = stream.read(MAX_INPUT_BYTES + 1)
            if len(content) > MAX_INPUT_BYTES:
                raise ValueError(
                    f"Upstream input exceeds {MAX_INPUT_BYTES} bytes: {name}",
                )
        except OSError as error:
            if isinstance(error, HTTPError) and not _temporary_http_error(error):
                raise
            if attempt == len(transports) - 1:
                raise
            time.sleep((0.25, 0.5)[attempt])
            continue
        break
    if sha256(content).hexdigest() != digest.lower():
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
