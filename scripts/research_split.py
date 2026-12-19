"""Lock a prospective research plan and audit two verified benchmark folders."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

from openfreqbench.application.research import plan_experiment, schedule
from openfreqbench.io.research import verify_benchmark

SCHEMA = "ofb-research-split-v1"
SHA256 = re.compile(r"[0-9a-f]{64}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_hash(value: str) -> str:
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise ValueError("Expected a lowercase SHA-256")
    return value


def read_plan(folder: Path) -> dict:
    return json.loads((folder / "plan.json").read_text(encoding="utf-8"))


def check_split(exploratory: dict, planned: dict) -> None:
    if planned["trials"] < 60:
        raise ValueError("Confirmation requires at least 60 trials per condition")
    a = range(exploratory["seed"], exploratory["seed"] + exploratory["trials"])
    b = range(planned["seed"], planned["seed"] + planned["trials"])
    if max(a.start, b.start) < min(a.stop, b.stop):
        raise ValueError("Exploratory and confirmatory seed ranges overlap")
    variable = {"seed", "trials", "mode", "method_sha256"}
    if {k: v for k, v in exploratory.items() if k not in variable} != {
        k: v for k, v in planned.items() if k not in variable
    }:
        raise ValueError("Research protocol differs between splits")


def input_ids(folder: Path, plan: dict) -> set[str]:
    """Read verified score identities, requiring one unique input per scheduled cell."""
    expected = set(schedule(plan))
    cells: dict[tuple[str, int], str] = {}
    with (folder / "scores.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["scenario"], int(row["seed"]))
            identity = checked_hash(row["signal_sha256"])
            if key not in expected or cells.setdefault(key, identity) != identity:
                raise ValueError("Unexpected or inconsistent input identity")
    if set(cells) != expected or len(set(cells.values())) != len(cells):
        raise ValueError("Missing or repeated input identities")
    return set(cells.values())


def lock_plan(
    exploratory: Path,
    method_sha256: str,
    mode: str,
    seed: int,
    trials: int,
    destination: Path,
) -> str:
    if destination.resolve().is_relative_to(exploratory.resolve()):
        raise ValueError("Store the lock outside the exploratory evidence")
    checksum, _ = verify_benchmark(exploratory)
    source = read_plan(exploratory)
    planned = plan_experiment(mode, checked_hash(method_sha256), seed, trials)
    check_split(source, planned)
    input_ids(exploratory, source)
    record = {
        "schema": SCHEMA,
        "exploratory_manifest_sha256": checksum,
        "exploratory_plan": source,
        "confirmatory_plan": planned,
    }
    body = (
        json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode("utf-8")
    with destination.open("xb") as stream:
        stream.write(body)
    return sha256(body)


def audit_lock(
    lock: Path,
    retained_sha256: str,
    exploratory: Path,
    confirmation: Path,
) -> dict:
    body = lock.read_bytes()
    if sha256(body) != checked_hash(retained_sha256):
        raise ValueError("Lock SHA-256 does not match the externally retained value")
    record = json.loads(body)
    if (
        set(record)
        != {
            "schema",
            "exploratory_manifest_sha256",
            "exploratory_plan",
            "confirmatory_plan",
        }
        or record["schema"] != SCHEMA
    ):
        raise ValueError("Unsupported lock schema")
    exploratory_hash, _ = verify_benchmark(exploratory)
    confirmation_hash, summary = verify_benchmark(confirmation)
    source, planned = record["exploratory_plan"], record["confirmatory_plan"]
    if (
        exploratory_hash != record["exploratory_manifest_sha256"]
        or read_plan(exploratory) != source
    ):
        raise ValueError("Exploratory benchmark differs from the lock")
    canonical = plan_experiment(
        planned["mode"],
        planned["method_sha256"],
        planned["seed"],
        planned["trials"],
    )
    if planned != canonical or read_plan(confirmation) != planned:
        raise ValueError("Confirmatory benchmark differs from the locked plan")
    check_split(source, planned)
    if input_ids(exploratory, source) & input_ids(confirmation, planned):
        raise ValueError("Exploratory and confirmatory inputs overlap")
    if not summary:
        raise ValueError("Missing confirmation results")
    withheld = [
        row
        for row in summary
        if row["status"] != "ok"
        or row["eligible"] != planned["trials"]
        or row["planned"] != planned["trials"]
    ]
    return {
        "split_verified": True,
        "comparisons_complete": not withheld,
        "available": len(summary) - len(withheld),
        "total": len(summary),
        "withheld": withheld,
        "lock_sha256": retained_sha256,
        "exploratory_manifest_sha256": exploratory_hash,
        "confirmatory_manifest_sha256": confirmation_hash,
        "confirmatory_method_sha256": planned["method_sha256"],
        "mode": planned["mode"],
        "trials_per_condition": planned["trials"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lock = commands.add_parser(
        "lock",
        help="Save a prospective plan before confirmation",
    )
    lock.add_argument("exploratory", type=Path)
    lock.add_argument("destination", type=Path)
    lock.add_argument("--method-sha256", required=True)
    lock.add_argument("--mode", choices=("offline", "streaming"), required=True)
    lock.add_argument("--seed", type=int, required=True)
    lock.add_argument("--trials", type=int, default=60)
    audit = commands.add_parser(
        "audit",
        help="Verify both folders against a retained lock",
    )
    audit.add_argument("lock", type=Path)
    audit.add_argument("exploratory", type=Path)
    audit.add_argument("confirmation", type=Path)
    audit.add_argument("--lock-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.command == "lock":
            result = lock_plan(
                args.exploratory,
                args.method_sha256,
                args.mode,
                args.seed,
                args.trials,
                args.destination,
            )
            print(result)
        else:
            result = audit_lock(
                args.lock,
                args.lock_sha256,
                args.exploratory,
                args.confirmation,
            )
            print(json.dumps(result, indent=2))
            if not result["comparisons_complete"]:
                parser.exit(
                    3,
                    "Split verified, but the joint comparison is incomplete. Retain all cases.\n",
                )
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
