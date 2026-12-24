"""Reconstruct Prony update counts from the two fixed #209 dispatch plans.

Counts are inferred from input identity, causal stride and worker assignment.
This is independent of the measured SVD calls in the diagnostic harness.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
from io import StringIO
import json
import math
from pathlib import Path

from scripts.bench275 import ends
from scripts.prony_prefix275 import schedule, write

from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, EVENT, generate

HANKEL_BYTES = 166 * 168 * 8
EVIDENCE = Path("docs/next/evidencia")


def payload(path):
    """Read either a local output or its archived gzip representation."""
    if path.is_file():
        return path.read_bytes()
    return gzip.decompress(path.with_suffix(path.suffix + ".gz").read_bytes())


def load_times(path, cases=CONDITIONS, blocks=BLOCKS):
    rows = {}
    with StringIO(payload(path).decode("utf8"), newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["name"]
            seconds = float(row["prediction_prony"])
            pid = int(row["pid"])
            if key in rows or pid < 1 or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(f"Invalid or duplicate timing for {key}")
            rows[key] = (pid, seconds)
    if set(rows) != {f"{case}-{b:02}.npz" for b in range(blocks) for case in cases}:
        raise ValueError("Timing inventory does not match the paired panel")
    return rows


def counts(rows, *, grouped, cases=CONDITIONS, blocks=BLOCKS, generator=generate):
    """The historical queue was submitted block first, then in condition order."""
    snapshots = {}
    prefix_jobs = updates = uncached = 0
    for block in range(blocks):
        if grouped:
            snapshots.clear()
            pids = {rows[f"{name}-{block:02}.npz"][0] for name in cases}
            if len(pids) != 1:
                raise ValueError("A grouped block must run on one process")
        names = schedule(block, cases, generator) if grouped else cases
        for name in names:
            pid, _ = rows[f"{name}-{block:02}.npz"]
            t, x, _, _ = generator(name, block)
            n = len(ends(len(x)))
            uncached += n
            updates += n
            if len(x) == 8001:
                key = (t[:EVENT].tobytes(), x[:EVENT].tobytes())
                if key == snapshots.get(pid):
                    updates -= len(ends(EVENT))
                else:
                    prefix_jobs += 1
                    snapshots[pid] = key
    return {
        "prefix_jobs": prefix_jobs,
        "updates": updates,
        "updates_without_cache": uncached,
        "logical_hankel_write_bytes": updates * HANKEL_BYTES,
    }


def combine(earlier, grouped, old_times, new_times, audits):
    if earlier["workers"] != grouped["workers"]:
        raise ValueError("Different worker budgets")
    total = BLOCKS * len(CONDITIONS)
    if any(r["records"] != total for r in (earlier, grouped)):
        raise ValueError("Full panels required")
    expected = {f"{case}-{b:02}" for b in range(BLOCKS) for case in CONDITIONS}
    if len(audits) != total or {r["name"] for r in audits} != expected:
        raise ValueError("Missing or duplicate validation records")
    if (
        grouped["prony_identical"] != total
        or not all(r["prony_identical"] is True for r in audits)
        or sum(r["prony_valid"] for r in audits) != grouped["valid_prony_samples"]
        or max(r["max_error_hz"] for r in audits) != grouped["max_error_hz"]
        or earlier["validation_failures"]
    ):
        raise ValueError("Inconsistent validation results")
    for rows, seconds, workers in (
        (
            old_times,
            earlier["stage_worker_seconds"]["prediction_prony"],
            earlier["workers"],
        ),
        (new_times, grouped["prony_worker_s"], grouped["workers"]),
    ):
        if len({pid for pid, _ in rows.values()}) != workers or not math.isclose(
            math.fsum(s for _, s in rows.values()),
            seconds,
            rel_tol=1e-10,
        ):
            raise ValueError("Unexpected process count or cumulative time")
    old = counts(old_times, grouped=False)
    new = counts(new_times, grouped=True)
    if old["updates_without_cache"] != new["updates_without_cache"]:
        raise ValueError("Different panel workloads")
    return {
        "historical_revision": earlier["revision"],
        "historical_pool_wall_s": earlier["pool_wall_seconds"],
        "historical_prony_worker_s": earlier["stage_worker_seconds"][
            "prediction_prony"
        ],
        "grouped": grouped,
        "inferred_historical": old,
        "inferred_grouped": new,
        "avoided_updates": old["updates"] - new["updates"],
        "avoided_fraction": 1 - new["updates"] / old["updates"],
        "observed_pool_time_fraction_saved": 1
        - grouped["pool_wall_s"] / earlier["pool_wall_seconds"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grouped", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    historical = EVIDENCE / "perfil232-produccion-resumen.json"
    old_csv = EVIDENCE / "perfil232-produccion-tiempos.csv"
    new_csv = args.grouped / "timings.csv"
    audit = args.grouped / "audit.json"
    result = combine(
        json.loads(historical.read_bytes())["full"],
        json.loads((args.grouped / "summary.json").read_bytes()),
        load_times(old_csv),
        load_times(new_csv),
        json.loads(payload(audit)),
    )
    result["input_file_sha256"] = {
        path.name: hashlib.sha256(payload(path)).hexdigest()
        for path in (historical, old_csv, new_csv, audit, args.grouped / "summary.json")
    }
    write(args.output, result)


if __name__ == "__main__":
    main()
