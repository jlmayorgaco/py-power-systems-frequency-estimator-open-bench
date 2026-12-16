"""Release draft assembly cannot indicate publication or signing."""

import pytest
from scripts.release_draft import build_release_draft


def test_draft_records_unpublished_state_and_artifact_provenance() -> None:
    draft = build_release_draft(
        {
            "schema": "ofb-release-artifacts-v1",
            "package": "openfreqbench",
            "version": "0.2.0.dev0",
            "git_sha": "a" * 40,
            "artifacts": [{"filename": "package.whl", "sha256": "b" * 64}],
        },
        "## Draft notes",
        {
            "bomFormat": "CycloneDX",
            "specVersion": "1.5",
            "components": [{"name": "numpy"}],
        },
    )
    assert draft["publication_state"] == "rehearsal_only_not_published"
    assert draft["signature_state"] == "not_signed"
    assert draft["sbom"]["component_count"] == 1
    assert draft["git_sha"] == "a" * 40


def test_draft_rejects_unverified_inputs() -> None:
    with pytest.raises(ValueError, match="unsupported schema"):
        build_release_draft({}, "", {})
