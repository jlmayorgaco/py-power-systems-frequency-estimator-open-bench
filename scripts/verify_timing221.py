"""Strict verifier for timing-221 evidence linked to its frozen registration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts import timing221

LOCK_SHA256 = "7d8daecdacff14204948ca6056909691ee818d1bdb216495e41c3a04c5434129"
SOURCE_SHA256 = "93a2203c7b021b841b9d5590f8e4f76dec7cd961bb2bfda283a5116933f1b1a5"
EXPLORATORY_SEED = 1000
EXPLORATORY_COUNT = 3
CONFIRMATORY_SEED = 50000
CONFIRMATORY_COUNT = 60


def _read_once(path: Path) -> tuple[bytes, dict[str, Any]]:
    data = path.read_bytes()
    result = json.loads(data.decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data, result


def _validate_runtime_fields(label: str, result: dict[str, Any]) -> None:
    environment = result.get("environment")
    if not isinstance(environment, dict) or any(
        not isinstance(environment.get(key), str) or not environment[key].strip()
        for key in ("python", "platform")
    ):
        raise ValueError(f"{label} evidence lacks Python or platform environment")
    for row in result["evidence"]:
        methods = row.get("methods")
        if not isinstance(methods, dict) or set(methods) - set(
            timing221.CONFIG["methods"],
        ):
            raise ValueError(f"{label} evidence contains an unknown method")
        for name, method in methods.items():
            if not isinstance(method, dict):
                raise ValueError(f"{label} {name} timing record is malformed")
            for field in ("init_ns", "wall_ns"):
                value = method.get(field)
                if type(value) is not int or value < 0:
                    raise ValueError(f"{label} {name} has an invalid {field}")


def verify_registered(
    confirmatory_path: Path,
    lock_path: Path,
    exploratory_path: Path,
) -> dict[str, Any]:
    """Verify registration, exploratory provenance, split and confirmatory data."""
    lock_bytes, lock = _read_once(lock_path)
    if timing221.sha(lock_bytes) != LOCK_SHA256:
        raise ValueError("Frozen timing-221 registration digest mismatch")
    timing221.validate_lock(lock, LOCK_SHA256)
    if lock.get("source_sha256") != SOURCE_SHA256:
        raise ValueError("Frozen timing-221 source identity mismatch")

    exploratory_bytes, exploratory = _read_once(exploratory_path)
    _, confirmatory = _read_once(confirmatory_path)
    for label, result, seed, count in (
        ("exploratory", exploratory, EXPLORATORY_SEED, EXPLORATORY_COUNT),
        ("confirmatory", confirmatory, CONFIRMATORY_SEED, CONFIRMATORY_COUNT),
    ):
        if (
            result.get("schema") != lock["config"]["schema"]
            or result.get("source_sha256") != SOURCE_SHA256
            or result.get("config") != lock["config"]
        ):
            raise ValueError(f"{label} evidence differs from the frozen registration")
        if (
            type(result.get("seed")) is not int
            or result["seed"] != seed
            or type(result.get("count")) is not int
            or result["count"] != count
        ):
            raise ValueError(f"Unexpected {label} split")
        _validate_runtime_fields(label, result)
        timing221.verify_evidence(result)

    if confirmatory.get("lock_sha256") != LOCK_SHA256:
        raise ValueError(
            "Confirmatory evidence does not link to the frozen registration",
        )
    exploratory_sha256 = timing221.sha(exploratory_bytes)
    if confirmatory.get("exploratory_sha256") != exploratory_sha256:
        raise ValueError("Confirmatory evidence does not link to this exploration")
    timing221.check_split(exploratory, confirmatory)
    return {
        "registration_sha256": LOCK_SHA256,
        "exploratory_sha256": exploratory_sha256,
        "confirmatory_seed": CONFIRMATORY_SEED,
        "confirmatory_count": CONFIRMATORY_COUNT,
        "status": "verified",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("confirmatory", type=Path)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--exploratory", type=Path, required=True)
    args = parser.parse_args(argv)
    result = verify_registered(args.confirmatory, args.lock, args.exploratory)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
