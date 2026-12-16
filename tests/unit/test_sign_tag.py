"""Check the release signing workflow's local security boundaries."""

from pathlib import Path
import re
from typing import Any, cast

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/sign-tag.yml"
GITSIGN_SHA256 = "2bc625472a08fea3bb6a57982c7d8b4978d1032251d305ceef3bf2ded0ca4483"


def _workflow() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        yaml.load(WORKFLOW.read_text(encoding="utf8"), Loader=yaml.BaseLoader),
    )


def test_signing_requires_manual_main_and_explicit_enablement() -> None:
    workflow = _workflow()
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert set(workflow["on"]["workflow_dispatch"]["inputs"]) == {"tag", "commit_sha"}
    assert workflow["permissions"] == {"contents": "read", "id-token": "write"}
    job = workflow["jobs"]["sign"]
    assert "github.ref == 'refs/heads/main'" in job["if"]
    assert "vars.OFB_ENABLE_SIGNING == 'true'" in job["if"]
    assert job["environment"] == "release-signing"
    checkout = job["steps"][0]
    assert checkout["with"]["persist-credentials"] == "false"
    assert checkout["with"]["fetch-depth"] == "0"


def test_signing_checks_identity_and_exports_only_tag_object() -> None:
    workflow = _workflow()
    job = workflow["jobs"]["sign"]
    steps = job["steps"]
    commands = "\n".join(step.get("run", "") for step in steps)
    assert "git rev-parse HEAD" in commands
    assert 'release_version.py check-tag "$TAG"' in commands
    assert 'git show-ref --verify --quiet "refs/tags/$TAG"' in commands
    assert "git config --local gpg.format x509" in commands
    assert "git config --local gpg.x509.program" in commands
    assert "git tag --sign --annotate" in commands
    assert 'verify-tag "$TAG"' in commands
    assert '--certificate-identity "$CERTIFICATE_IDENTITY"' in commands
    assert (
        "--certificate-oidc-issuer https://token.actions.githubusercontent.com"
        in commands
    )
    assert 'git cat-file tag "refs/tags/$TAG" > tag.object' in commands
    assert GITSIGN_SHA256 in commands and "sha256sum --check --strict" in commands
    assert "gitsign_0.18.0_linux_amd64" in commands
    assert not re.search(r"git\s+push|gh\s+release|--private-key|\$\{\{", commands)
    signer = next(step for step in steps if "verify-tag" in step.get("run", ""))
    assert signer["env"]["GITSIGN_TOKEN_PROVIDER"] == "github-actions"
    uploads = [step for step in steps if "upload-artifact" in step.get("uses", "")]
    assert len(uploads) == 1
    assert uploads[0]["with"]["name"] == "signed-tag-object"
    assert uploads[0]["with"]["path"] == "tag.object"
