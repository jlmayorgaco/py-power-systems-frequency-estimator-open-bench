"""Minimal, locally reviewed claims derived from verified private study bundles."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from openfreqbench.reports.reproduction_bundle import verify_bundle

SCHEMA = "ofb-study-submission-v1"
MAX_BYTES = 4096


def public_claim(metadata: dict[str, Any]) -> dict[str, Any]:
    """Project only the public allowlist from private bundle metadata."""
    plan = metadata["configuration"]
    digest = metadata["plan_sha256"]
    runs = plan["runs"]
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid plan identity")
    if type(runs) is not int or not 1 <= runs <= 1_000_000:
        raise ValueError("Invalid run count")
    if plan["scenario"]["id"] != "IBR_Fault_v1":
        raise ValueError("Only synthetic IBR studies can be submitted")
    return {"plan_sha256": digest, "scenario": "IBR_Fault_v1", "trials": runs}


def canonical(value: object) -> str:
    """Serialize the schema deterministically, including its terminating newline."""
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    )


def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def validate_submission(value: Any) -> dict[str, Any]:
    """Reject extra fields, invalid types and altered content before comparison."""
    if not isinstance(value, dict) or set(value) != {
        "schema",
        "study",
        "evidence_sha256",
        "content_sha256",
    }:
        raise ValueError("Invalid submission keys")
    evidence = value["evidence_sha256"]
    if not isinstance(evidence, str) or not re.fullmatch(r"[a-f0-9]{64}", evidence):
        raise ValueError("Invalid evidence identity")
    study = value["study"]
    if not isinstance(study, dict) or set(study) != {
        "plan_sha256",
        "scenario",
        "trials",
    }:
        raise ValueError("Invalid study keys")
    claim = public_claim(
        {
            "configuration": {
                "scenario": {"id": study["scenario"]},
                "runs": study["trials"],
            },
            "plan_sha256": study["plan_sha256"],
        },
    )
    payload = {"schema": SCHEMA, "study": claim, "evidence_sha256": evidence}
    if value["schema"] != SCHEMA or value["content_sha256"] != _digest(payload):
        raise ValueError("Invalid submission schema or digest")
    return {**payload, "content_sha256": _digest(payload)}


def submission_for_bundle(folder: Path) -> dict[str, Any]:
    """Verify all private evidence before deriving a public claim."""
    count = verify_bundle(folder)
    metadata = json.loads((folder / "bundle.json").read_text(encoding="utf-8"))
    claim = public_claim(metadata)
    if claim["trials"] != count:
        raise ValueError("Bundle count mismatch")
    payload = {
        "schema": SCHEMA,
        "study": claim,
        "evidence_sha256": _digest(metadata["files"]),
    }
    return validate_submission({**payload, "content_sha256": _digest(payload)})


def verify_submission(folder: Path, submission: Path) -> dict[str, Any]:
    """Check the claim against its local bundle, without publishing either file."""
    expected = submission_for_bundle(folder)
    with submission.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Submission exceeds size limit")
    actual = validate_submission(
        json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys),
    )
    if actual != expected:
        raise ValueError("Submission does not match the supplied bundle")
    return actual


def export_submission(folder: Path, output: Path) -> dict[str, Any]:
    """Create a new local file exclusively after verifying the bundle."""
    if output.resolve().is_relative_to(folder.resolve()):
        raise ValueError("Submission must be outside the private bundle")
    value = submission_for_bundle(folder)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(canonical(value))
    return value
