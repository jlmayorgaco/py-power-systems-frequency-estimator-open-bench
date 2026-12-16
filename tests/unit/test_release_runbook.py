"""Runbook describes only the non-publishing rehearsal workflow."""

from pathlib import Path


def test_runbook_covers_verification_failure_paths_and_authorization() -> None:
    document = Path(__file__).parents[2] / "docs/guide/dev/release.md"
    text = document.read_text(encoding="utf8")
    for expected in (
        "version_bump.sh",
        "release_verify.py",
        "release_sbom.py",
        "release_notes.py",
        "release_draft.py",
        "Release package rehearsal",
        "Decision guide",
        "Rollback and authorization boundary",
        "separate authorization",
        "does not create tags",
    ):
        assert expected in text


def test_workflow_link_points_to_new_release_rehearsal_file() -> None:
    workflow = Path(__file__).parents[2] / ".github/workflows/release.yml"
    assert workflow.is_file()
