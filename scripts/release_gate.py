"""Validate a tagged rehearsal directory offline before drafting a release."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

from scripts.release_build import verify_provenance
from scripts.release_verify import verify_dist


def verify_candidate(directory: Path, tag: str, sha: str) -> None:
    """Require a stable version, exact asset list, reviewed notes and provenance."""
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected an existing stable version tag")
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Expected a full commit SHA")
    version = tag[1:]
    names = {
        "CHANGELOG.md",
        f"openfreqbench-{version}-py3-none-any.whl",
        f"openfreqbench-{version}.tar.gz",
        "release-artifacts.json",
        "openfreqbench.cdx.json",
        "release-notes-draft.md",
        "release-draft.json",
    }
    files = list(directory.iterdir())
    if {p.name for p in files} != names | {"SHA256SUMS"} or any(
        p.is_symlink() or not p.is_file() for p in files
    ):
        raise ValueError("Unexpected or missing release assets")
    checksums = (directory / "SHA256SUMS").read_text("utf8").splitlines()
    expected = {
        f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  dist/{name}"
        for name in names
    }
    if len(checksums) != len(expected) or set(checksums) != expected:
        raise ValueError("Release checksum mismatch")
    report = verify_dist(directory, expected_version=version, git_sha=sha, tag=tag)
    stored = json.loads((directory / "release-artifacts.json").read_text("utf8"))
    if report != stored:
        raise ValueError("Package manifest, tag or commit mismatch")
    verify_provenance(directory, version=version, git_sha=sha)
    metadata = json.loads((directory / "release-draft.json").read_text("utf8"))
    notes = (directory / "release-notes-draft.md").read_text("utf8")
    if (
        metadata.get("git_sha") != sha
        or metadata.get("version") != version
        or metadata.get("notes_markdown") != notes
        or not notes.strip()
    ):
        raise ValueError("Draft and attached notes must describe this build")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("tag")
    parser.add_argument("sha")
    args = parser.parse_args()
    verify_candidate(args.directory, args.tag, args.sha)
