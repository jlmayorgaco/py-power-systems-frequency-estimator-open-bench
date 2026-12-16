"""Assemble a local, unpublished release draft from verified rehearsal files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


def build_release_draft(
    artifact_manifest: dict[str, Any],
    notes: str,
    sbom: dict[str, Any],
) -> dict[str, Any]:
    """Combine package provenance with notes and SBOM component counts."""
    if artifact_manifest.get("schema") != "ofb-release-artifacts-v1":
        raise ValueError("artifact manifest has an unsupported schema")
    if artifact_manifest.get("package") != "openfreqbench" or not artifact_manifest.get(
        "version",
    ):
        raise ValueError("artifact manifest must identify openfreqbench and a version")
    if sbom.get("bomFormat") != "CycloneDX" or not isinstance(
        sbom.get("components"),
        list,
    ):
        raise ValueError("SBOM must be a CycloneDX document with components")
    return {
        "schema": "ofb-release-draft-v1",
        "publication_state": "rehearsal_only_not_published",
        "signature_state": "not_signed",
        "package": artifact_manifest["package"],
        "version": artifact_manifest["version"],
        "git_sha": artifact_manifest.get("git_sha"),
        "artifacts": artifact_manifest.get("artifacts", []),
        "notes_markdown": notes,
        "sbom": {
            "format": sbom["bomFormat"],
            "spec_version": sbom.get("specVersion"),
            "component_count": len(sbom["components"]),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--notes", type=Path, required=True)
    parser.add_argument("--sbom", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.artifacts.read_text(encoding="utf8"))
        sbom = json.loads(args.sbom.read_text(encoding="utf8"))
        notes = args.notes.read_text(encoding="utf8")
        if not isinstance(manifest, dict) or not isinstance(sbom, dict):
            raise ValueError("artifact manifest and SBOM must be JSON objects")
        draft = build_release_draft(manifest, notes, sbom)
        args.output.write_text(
            json.dumps(draft, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf8",
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Wrote local rehearsal draft: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
