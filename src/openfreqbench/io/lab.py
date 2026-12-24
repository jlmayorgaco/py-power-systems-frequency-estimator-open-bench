"""Public metadata for synthetic research-v1 runs. Nothing here executes a method."""

from __future__ import annotations

import hashlib
import importlib.resources
from pathlib import Path
import re
import stat

from openfreqbench.application.identity import digest
from openfreqbench.application.lab_environment import CORE_DISTRIBUTIONS, version_lock
from openfreqbench.application.research import Row
from openfreqbench.io.research import _json, read_trials, verify_benchmark
from openfreqbench.io.trace_store import file_hash, write_json

_FORMAT = "ofb-lab-v1"
_ROOT = {"bundle.json", "requirements.lock", "evidence"}
_SHA = re.compile("[0-9a-f]{64}")
_NAME = re.compile("[a-z0-9]+(?:-[a-z0-9]+)*")
_CORE_FILES = (
    "application/research.py",
    "application/research_types.py",
    "adapters/research_method.py",
    "io/research.py",
    "metrics/research.py",
    "metrics/research_controls.py",
    "scenarios/matrix.py",
)


def core_hashes() -> dict[str, str]:
    """Record engine components separately from the user-declared inputs."""
    root = importlib.resources.files("openfreqbench")
    return {
        key: hashlib.sha256(root.joinpath(key).read_bytes()).hexdigest()
        for key in _CORE_FILES
    }


def requirements(lock: dict[str, str]) -> bytes:
    if (
        not isinstance(lock, dict)
        or not {"python", "openfreqbench", *CORE_DISTRIBUTIONS} <= lock.keys()
    ):
        raise ValueError("Missing version lock")
    for name, version in lock.items():
        if not _NAME.fullmatch(name) or not re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9.+!_-]*",
            version,
        ):
            raise ValueError("Invalid distribution or version")
    return "".join(
        f"{name}=={lock[name]}\n" for name in sorted(lock) if name != "python"
    ).encode("ascii")


def is_link(path: Path) -> bool:
    """Reject directory junctions on Windows, including on Python 3.10."""
    return path.is_symlink() or (
        getattr(path.lstat(), "st_reparse_tag", None)
        == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)
    )


def assets(paths: list[Path]) -> list[str]:
    """Preserve declared order, never a path or basename."""
    for path in paths:
        if is_link(path) or not path.is_file():
            raise ValueError("Expected local regular files")
    return [file_hash(p) for p in paths]


def _describe(
    evidence: Path,
    checksum: str,
    lock: dict[str, str],
    modules: list[str],
    weights: list[str],
    license_id: str,
    engine: dict[str, str],
) -> Row:
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9.+-]{0,79}", license_id):
        raise ValueError("Use one license identifier or NOASSERTION")
    if not isinstance(engine, dict) or set(engine) != set(_CORE_FILES):
        raise ValueError("Invalid engine inventory")
    if (
        not isinstance(modules, list)
        or not isinstance(weights, list)
        or not all(_SHA.fullmatch(h) for h in [*engine.values(), *modules, *weights])
    ):
        raise ValueError("Invalid asset identity")
    plan = _json(evidence / "plan.json")
    if lock["openfreqbench"] != plan["package_version"]:
        raise ValueError("Package version differs from the protocol")
    inputs = []
    failed = 0
    for rec in read_trials(evidence, plan):
        inputs.append(rec.signal_sha256)
        failed += int(rec.reasons[0] is not None)
    flags = " --module MODULE" * len(modules) + " --weight WEIGHTS" * len(weights)
    return {
        "schema": _FORMAT,
        "evidence_sha256": checksum,
        "protocol": plan,
        "input_sha256": inputs,
        "failed_trials": failed,
        "versions": lock,
        "lock_sha256": hashlib.sha256(requirements(lock)).hexdigest(),
        "engine_sha256": engine,
        "module_sha256": modules,
        "weight_sha256": weights,
        "licenses": {
            "openfreqbench": "Apache-2.0",
            "method": license_id,
            "assets": "NOASSERTION",
        },
        "commands": {
            "install": "python -m pip install --no-index --find-links WHEELHOUSE -r BUNDLE/requirements.lock",
            "review": "ofb lab verify BUNDLE --expected-sha256 DIGEST",
            "reproduce": "ofb lab reproduce BUNDLE TRUSTED_METHOD --expected-sha256 DIGEST"
            + flags,
        },
    }


def seal_lab(
    folder: Path,
    lock: dict[str, str],
    modules: list[str],
    weights: list[str],
    license_id: str,
) -> None:
    evidence = folder / "evidence"
    checksum, _ = verify_benchmark(evidence)
    report = _describe(
        evidence,
        checksum,
        lock,
        modules,
        weights,
        license_id,
        core_hashes(),
    )
    (folder / "requirements.lock").write_bytes(requirements(lock))
    write_json(folder / "bundle.json", report)


def read_lab(folder: Path, expected: str | None = None) -> tuple[Row, Row]:
    """Reconstruct the inventory and rescore all predictions before any replay."""
    if is_link(folder) or {item.name for item in folder.iterdir()} != _ROOT:
        raise ValueError("Unexpected bundle contents")
    if any(is_link(p) for p in folder.rglob("*")):
        raise ValueError("Links are not permitted in a research bundle")
    path = folder / "bundle.json"
    checksum = file_hash(path)
    if expected is not None and expected != checksum:
        raise ValueError("Bundle digest differs from the external reference")
    data = _json(path)
    lock = data["versions"]
    if (folder / "requirements.lock").read_bytes() != requirements(lock):
        raise ValueError("Version lock changed")
    evidence = folder / "evidence"
    verified, _ = verify_benchmark(evidence, expected_sha256=data["evidence_sha256"])
    actual = _describe(
        evidence,
        verified,
        lock,
        data["module_sha256"],
        data["weight_sha256"],
        data["licenses"]["method"],
        data["engine_sha256"],
    )
    if digest(actual) != digest(data) or file_hash(path) != checksum:
        raise ValueError("Manifest differs from the rescored bundle")
    # A reviewer can rescore without dependencies used only by the author.
    local = version_lock()
    for name in lock.keys() - local.keys():
        try:
            local[name] = version_lock((name,))[name]
        except ValueError:
            continue
    changes = sorted(
        k for k in local.keys() | lock.keys() if local.get(k) != lock.get(k)
    )
    return data, {
        "bundle_sha256": checksum,
        "externally_pinned": expected is not None,
        "integrity": "verified",
        "rescored_trials": len(actual["input_sha256"]),
        "failed_trials": actual["failed_trials"],
        "environment_differences": changes,
        "engine_matches": core_hashes() == data["engine_sha256"],
        "predictions_reproduced": False,
    }
