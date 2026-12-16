"""Public contribution rules work without a Git checkout or network access."""

from datetime import date
from pathlib import Path
import re
import subprocess

import pytest
from scripts import contribution as policy, release_changelog
import yaml

ROOT = Path(__file__).resolve().parents[2]
BASE = "a" * 40
HEAD = "b" * 40


@pytest.mark.parametrize("kind", policy.TYPES)
def test_supported_types_match_branch_and_header(kind):
    policy.check_branch(f"{kind}/92-compare-signals")
    policy.check_subject(f"{kind}(metrics): compare two windows", title=True)
    policy.check_message(f"{kind}: handle input\n\nRefs: #92\n")


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "alice/dev",
        "feat/",
        "fix/new_bug",
        "fix/A B",
        "docs/deep/topic",
        "feature/add-report",
    ],
)
def test_branch_needs_a_stable_prefix_and_slug(branch):
    with pytest.raises(ValueError):
        policy.check_branch(branch)


@pytest.mark.parametrize(
    "subject",
    [
        "bug(api): correct units",
        "feat(): add CSV",
        "fix(metrics) : test",
        "fix(report):  missing",
        "docs: ",
        "misc: change something",
        "fix(cli): multiline\nbody",
        "test: " + "x" * 95,
        "fix: hello\tthere",
    ],
)
def test_malformed_header_is_rejected(subject):
    with pytest.raises(ValueError):
        policy.check_subject(subject)


def test_scope_for_titles_and_blank_line_for_message_body():
    policy.check_subject("fix(cli)!: rename command", title=True)
    policy.check_message("fix(cli): support UTF-8\n\nDescripción\n")
    with pytest.raises(ValueError):
        policy.check_subject("fix: rename command", title=True)
    with pytest.raises(ValueError, match="blank line"):
        policy.check_message("feat: show data\nRefs: #92")


def test_first_push_and_commit_body_are_checked(monkeypatch):
    def log(args):
        assert f"origin/main..{HEAD}" in args
        return f"{HEAD}\0docs(repo): clarify versions\n\nRefs: #92\n\0{BASE}\0bad\n\0".encode()

    monkeypatch.setattr(subprocess, "check_output", log)
    with pytest.raises(ValueError, match=BASE[:12]):
        policy.check_range("0" * 40, HEAD)
    with pytest.raises(ValueError, match="identifiers"):
        policy.check_range("--help", HEAD)


@pytest.mark.parametrize("marker", ["BREAKING CHANGE", "BREAKING-CHANGE"])
def test_full_history_keeps_migration_instructions(monkeypatch, tmp_path, marker):
    message = f"feat(api): rename key\n\n{marker}: use frequency_hz\n"
    history = f"{HEAD}\0{message}\0{BASE}\0historical subject\n\0"
    monkeypatch.setattr(subprocess, "check_output", lambda _: history.encode())
    out = tmp_path / "CHANGELOG.md"
    assert (
        release_changelog.main(
            [
                "--version",
                "0.2.0",
                "--date",
                date(2026, 12, 16).isoformat(),
                "--previous-tag",
                BASE,
                "--repository",
                "https://github.com/example/project",
                "--from-git",
                BASE,
                HEAD,
                "--output",
                str(out),
            ],
        )
        == 0
    )
    text = out.read_text(encoding="utf8")
    assert "### Breaking Changes" in text and "use frequency_hz" in text
    assert "historical subject" not in text


def test_actions_are_pinned_to_full_revisions():
    workflows = ROOT / ".github/workflows"
    for path in workflows.glob("*.yml"):
        workflow = yaml.load(path.read_text(encoding="utf8"), Loader=yaml.BaseLoader)
        for job in workflow["jobs"].values():
            for step in job.get("steps", []):
                action = step.get("uses", "")
                if action and not action.startswith("./"):
                    assert re.fullmatch(r"[^@ ]+@[0-9a-f]{40}", action), (path, action)


def test_commit_hook_and_read_only_ci_use_the_same_checker():
    config = yaml.safe_load(
        (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf8"),
    )
    assert "commit-msg" in config["default_install_hook_types"]
    local = next(entry for entry in config["repos"] if entry["repo"] == "local")
    assert any(
        hook["stages"] == ["commit-msg"]
        and "scripts/contribution.py --message-file" in hook["entry"]
        for hook in local["hooks"]
    )
    path = ROOT / ".github/workflows/contributions.yml"
    workflow = yaml.load(path.read_text(encoding="utf8"), Loader=yaml.BaseLoader)
    assert workflow["permissions"] == {"contents": "read"}
    assert "edited" in workflow["on"]["pull_request"]["types"]
    commands = [
        s["run"] for s in workflow["jobs"]["conventions"]["steps"] if "run" in s
    ]
    assert all(
        "scripts/contribution.py" in cmd and "${{" not in cmd for cmd in commands
    )
    assert all(
        any(flag in cmd for cmd in commands)
        for flag in ("--title", "--branch", "--range")
    )
