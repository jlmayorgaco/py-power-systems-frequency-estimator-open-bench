"""Verify paired evidence against frozen inputs without importing estimator code."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import hashlib
from io import BytesIO
import json
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

import numpy as np

from openfreqbench.application.panel_protocol import checkpoint_id, fingerprint, plan
from openfreqbench.application.panel_signals import (
    BLOCKS,
    CONDITIONS,
    Array,
    array_hash,
    generate,
)

_KEYS = (
    "case",
    "block",
    "time",
    "voltage",
    "reference",
    "phase",
    "predictions",
    "failures",
    "input_sha256",
    "protocol",
)


@dataclass(frozen=True)
class Record:
    case: str
    block: int
    time: Array
    voltage: Array
    reference: Array
    phase: float
    predictions: Array
    failures: tuple[str, ...]
    input_sha256: str
    trace_sha256: str


def read_plan(evidence: Path) -> dict[str, Any]:
    path = evidence / "plan.json"
    if path.is_symlink() or (evidence / "traces").is_symlink() or not path.is_file():
        raise ValueError("Expected a local campaign with a plan")
    doc = json.loads(path.read_bytes())
    if (
        not isinstance(doc, dict)
        or "settings" not in doc
        or fingerprint(doc) != fingerprint(plan(doc["settings"]))
    ):
        raise ValueError("Unrecognized paired campaign plan")
    return doc


def read_runtime(evidence: Path) -> dict[str, Any]:
    path = evidence / "runtime.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing runtime provenance")
    doc = json.loads(path.read_bytes())
    if (
        not isinstance(doc, dict)
        or not {"machine", "python", "system", "versions", "libraries"}.issubset(doc)
        or not isinstance(doc["versions"], dict)
        or not {"numpy", "scipy", "numba", "llvmlite", "threadpoolctl"}.issubset(
            doc["versions"],
        )
    ):
        raise ValueError("Invalid runtime provenance")
    return doc


def read_record(folder: Path, case: str, block: int, identity: str) -> Record:
    if case not in CONDITIONS or type(block) is not int or not 0 <= block < BLOCKS:
        raise ValueError("Unexpected trial identity")
    path = folder / "traces" / f"{case}-{block:02}.npz"
    stamp = path.with_suffix(".sha256")
    if path.is_symlink() or stamp.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError(f"Unexpected checkpoint {path.name}")
    snapshot = path.read_bytes()
    checksum = hashlib.sha256(snapshot).hexdigest()
    if stamp.read_text("ascii") != identity + " " + checksum:
        raise ValueError(f"Checkpoint checksum mismatch {path.name}")
    try:
        with ZipFile(BytesIO(snapshot)) as archive:
            if (
                sorted(archive.namelist()) != sorted(key + ".npy" for key in _KEYS)
                or sum(entry.file_size for entry in archive.infolist()) > 2_000_000
            ):
                raise ValueError("Unexpected archive layout")
        with np.load(BytesIO(snapshot), allow_pickle=False) as saved:
            data = {key: saved[key] for key in _KEYS}
        if not all(isinstance(a, np.ndarray) for a in data.values()):
            raise ValueError("Invalid member")
    except (BadZipFile, TypeError, EOFError, OSError, ValueError) as exc:
        raise ValueError(f"Unreadable paired record {path.name}") from exc
    t, v, f, phi = generate(case, block)
    for key, value in (
        ("case", case),
        ("block", block),
        ("phase", phi),
        ("protocol", identity),
    ):
        if data[key].shape != () or data[key].item() != value:
            raise ValueError(f"Unexpected {key} for {path.name}")
    for key, target in (("time", t), ("voltage", v), ("reference", f)):
        a = data[key]
        if (
            a.dtype != np.float64
            or a.shape != target.shape
            or not np.allclose(a, target, atol=0 if key == "time" else 1e-12, rtol=0)
        ):
            raise ValueError(f"Reconstructed {key} differs for {path.name}")
    input_hash = array_hash(data["voltage"])
    if data["input_sha256"].shape != () or data["input_sha256"].item() != input_hash:
        raise ValueError("Signal hash mismatch")
    y = data["predictions"]
    errors = data["failures"]
    if (
        y.shape != (16, len(t))
        or y.dtype != np.float64
        or np.isinf(y).any()
        or errors.shape != (16,)
        or errors.dtype.kind != "U"
    ):
        raise ValueError(f"Invalid predictions for {path.name}")
    failures = tuple(str(msg) for msg in errors)
    for row, reason in zip(y, failures, strict=True):
        if bool(reason) == bool(np.isfinite(row).any()) or (
            reason and not reason.isidentifier()
        ):
            raise ValueError(f"Inconsistent failure status in {path.name}")
    return Record(
        case,
        block,
        t,
        data["voltage"],
        data["reference"],
        phi,
        y,
        failures,
        input_hash,
        checksum,
    )


def records(evidence: Path, case: str, identity: str) -> Iterator[Record]:
    for block in range(BLOCKS):
        yield read_record(evidence, case, block, identity)


def check_inventory(evidence: Path) -> None:
    directory = evidence / "traces"
    expected = {
        f"{case}-{block:02}.{ext}"
        for case in CONDITIONS
        for block in range(BLOCKS)
        for ext in ("npz", "sha256")
    }
    observed = {p.name for p in directory.iterdir()}
    if expected != observed:
        raise ValueError(
            f"Expected 2700 records with checksums. Missing {len(expected-observed)}, extra {len(observed-expected)}",
        )


def verified_inventory(
    evidence: Path,
    expected_sha256: str | None = None,
) -> tuple[str, int, dict[str, str]]:
    if expected_sha256 is not None and (
        len(expected_sha256) != 64
        or any(c not in "0123456789abcdef" for c in expected_sha256)
    ):
        raise ValueError(
            "Expected a SHA-256 digest of 64 lowercase hexadecimal characters",
        )
    contract = read_plan(evidence)
    check_inventory(evidence)
    runtime = read_runtime(evidence)
    identity = checkpoint_id(fingerprint(contract), runtime)
    hashes = {}
    seen = set()
    failures = 0
    for case in CONDITIONS:
        for trial in records(evidence, case, identity):
            if trial.input_sha256 in seen:
                raise ValueError("Duplicate observation in paired campaign")
            seen.add(trial.input_sha256)
            hashes[f"{case}-{trial.block:02}"] = trial.trace_sha256
            failures += sum(map(bool, trial.failures))
    key = fingerprint([fingerprint(contract), runtime, hashes])
    if expected_sha256 is not None and key != expected_sha256:
        raise ValueError("Evidence differs from the externally retained digest")
    return key, failures, hashes


def verify_panel(evidence: Path, expected_sha256: str | None = None) -> tuple[str, int]:
    key, failures, _ = verified_inventory(evidence, expected_sha256)
    return key, failures
