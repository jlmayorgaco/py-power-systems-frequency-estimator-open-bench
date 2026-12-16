"""Release workflow remains a read-only rehearsal with artifact outputs only."""

from pathlib import Path

import yaml


def test_release_workflow_has_read_only_permissions_and_no_publish_step() -> None:
    path = Path(__file__).parents[2] / ".github/workflows/release.yml"
    content = path.read_text(encoding="utf8")
    workflow = yaml.load(content, Loader=yaml.BaseLoader)
    assert workflow["permissions"] == {"contents": "read"}
    assert "workflow_dispatch" in workflow["on"]
    assert workflow["on"]["push"]["branches"] == ["main"]
    assert "actions/upload-artifact@v4" in content
    assert "scripts/release_build.py" in content
    assert "--curated-changelog CHANGELOG.md" in content
    assert ".commits[].author.login" in content
    assert content.count("PACKAGE_TAG: ${{ inputs.package_tag }}") == 2
    assert 'check-tag "${{ inputs.package_tag }}"' not in content
    assert "actions/create-release" not in content
    assert "contents: write" not in content
    assert "gh release create" not in content
    assert "GITHUB_TOKEN" not in content


def test_draft_wheel_runs_the_documented_example_before_upload() -> None:
    path = Path(__file__).parents[2] / ".github/workflows/release.yml"
    workflow = yaml.load(path.read_text(encoding="utf8"), Loader=yaml.BaseLoader)
    steps = workflow["jobs"]["build-and-verify"]["steps"]
    index = next(
        i for i, step in enumerate(steps) if "first-50ms" in step.get("run", "")
    )
    assert steps[index]["if"] == "matrix.python-version == '3.12'"
    assert any(
        "actions/upload-artifact" in s.get("uses", "") for s in steps[index + 1 :]
    )
    commands = steps[index]["run"]
    checks = [
        "python -m venv",
        "pip install dist/*.whl",
        'cd "$work"',
        "pip check",
        "study run --engine python --runs 2 --workers 1 -o first",
        "study verify first",
        "study report first --window-ms 50 -o first-50ms",
        "test -s first/report/index.html",
        "test -s first-50ms/index.html",
    ]
    positions = [commands.index(check) for check in checks]
    assert positions == sorted(positions)


def test_public_dependency_audit_covers_tags_and_manual_opt_in() -> None:
    path = Path(__file__).parents[2] / ".github/workflows/release.yml"
    content = path.read_text(encoding="utf8")
    workflow = yaml.load(content, Loader=yaml.BaseLoader)
    job = workflow["jobs"]["dependency-audit"]
    assert "workflow_dispatch" in job["if"]
    assert "inputs.run_dependency_audit" in job["if"]
    assert "github.ref_type == 'tag'" in job["if"]
    assert "pip-audit . --progress-spinner off" in content
    assert "upload-artifact" not in job["steps"][-1].get("uses", "")


def test_remote_draft_has_explicit_opt_in_and_no_publication():
    path = Path(__file__).parents[2] / ".github/workflows/draft.yml"
    content = path.read_text(encoding="utf8")
    workflow = yaml.load(content, Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    job = workflow["jobs"]["draft"]
    assert "vars.OFB_ENABLE_DRAFTS == 'true'" in job["if"]
    assert "refs/heads/main" in job["if"]
    assert job["environment"] == "release-draft"
    assert "--draft --verify-tag" in content
    assert "gh release edit" not in content
    assert "vars.OFB_ENABLE_SIGNING == 'true'" in job["if"]
    assert job["permissions"]["id-token"] == "write"
    assert "SHA256SUMS.sigstore.json" in content
    assert (
        "sign-tag.yml@refs/heads/main" in content
        and "draft.yml@refs/heads/main" in content
    )
    sequence = [
        "scripts.release_gate",
        'verify-tag "$TAG"',
        "sha256sum --check --strict dist/SHA256SUMS",
        "cosign sign-blob",
        "cosign verify-blob",
        "gh release create",
    ]
    positions = [content.index(needle) for needle in sequence]
    assert positions == sorted(positions)
