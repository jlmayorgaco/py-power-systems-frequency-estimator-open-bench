"""Private offline reproduction packages restricted to synthetic paired studies."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
from typing import Any

from openfreqbench.io.trace_store import (
    DirectoryTraceStore,
    file_hash,
    new_directory,
    write_json,
)

_MANIFEST = "bundle.json"
_FORMAT = "ofb-private-study-v1"


def _describe(folder: Path) -> dict[str, Any]:
    evidence = folder / "evidence"
    store = DirectoryTraceStore(evidence)
    info = store.metadata()
    plan = info["plan"]
    if plan["scenario"]["id"] != "IBR_Fault_v1":
        raise ValueError("Private export supports only synthetic IBR studies")
    allowed = {
        "version",
        "backend",
        "python",
        "numpy",
        "platform",
        "components",
        "code_sha256",
    }
    if set(info["provenance"]) - allowed:
        raise ValueError("Unexpected provenance field")
    encoded = json.dumps(info, ensure_ascii=False)
    if re.search(r'"\s*(?:[A-Za-z]:|/|~[/\\]|\\\\)|@', encoded):
        raise ValueError("Private paths and personal identifiers cannot be exported")
    store.verify()
    files = [
        "plan.lock.json",
        "manifest.json",
        "manifest.sha256",
        *(c["file"] for c in info["cases"]),
    ]
    return {
        "format": _FORMAT,
        "visibility": "private",
        "plan_sha256": info["plan_sha256"],
        "configuration": plan,
        "versions": info["provenance"],
        "requirements": "Install the recorded OpenFreqBench and NumPy versions. Neither Python nor native binaries are bundled. Replay scoring needs no native library.",
        "files": {f"evidence/{name}": file_hash(evidence / name) for name in files},
    }


def verify_bundle(folder: Path) -> int:
    """Rebuild the checksum inventory from verified traces without trusting paths in bundle.json."""
    manifest = folder / _MANIFEST
    if folder.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Invalid bundle path")
    files = set()
    for entry in folder.rglob("*"):
        if entry.is_symlink():
            raise ValueError("No symbolic links allowed in a bundle")
        if entry.is_file():
            files.add(entry.relative_to(folder).as_posix())
    actual = _describe(folder)
    if files != {_MANIFEST, *actual["files"]}:
        raise ValueError("Unexpected or missing files in reproduction package")
    if json.loads(manifest.read_text(encoding="utf-8")) != actual:
        raise ValueError("Bundle manifest differs from verified evidence")
    return len(actual["configuration"]["seeds"])


def create_bundle(study: Path, output: Path) -> Path:
    """Copy only known study evidence, excluding recordings, logs and arbitrary sidecars."""
    metadata = _describe(study)
    with new_directory(output) as folder:
        for name in metadata["files"]:
            source = study / name
            if (
                not source.resolve().is_relative_to(study.resolve())
                or source.is_symlink()
            ):
                raise ValueError("Evidence outside study")
            (folder / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source, folder / name)
        write_json(folder / _MANIFEST, metadata)
        verify_bundle(folder)
    return output
