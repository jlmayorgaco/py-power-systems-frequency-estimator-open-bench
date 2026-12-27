"""The protocol order check, on temporary Git repositories."""

from pathlib import Path
import shutil
import subprocess

import pytest
from scripts import protocol_order as order

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

PROTOCOL = "protocols/study.json"
EVIDENCE = "evidence/study"


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def commit(root: Path, files: dict[str, str], message: str = "step") -> str:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    for key, value in (
        ("user.name", "Test"),
        ("user.email", "test@example.invalid"),
        ("commit.gpgsign", "false"),
        ("core.autocrlf", "false"),
        ("core.hooksPath", str(tmp_path / "no-hooks")),
    ):
        git(root, "config", key, value)
    commit(root, {"README": "base"})
    return root


def run(root: Path, *evidence: str, **options: str) -> order.Report:
    return order.check(root, PROTOCOL, list(evidence or [EVIDENCE]), **options)


def pushes(monkeypatch: pytest.MonkeyPatch, *heads: str) -> None:
    events = [(f"2026-01-01T00:00:0{i}Z", head) for i, head in enumerate(heads)]
    monkeypatch.setattr(order, "push_events", lambda *_: events)


def test_protocol_before_evidence_is_established(repo: Path) -> None:
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    report = run(repo)
    assert report.order.status == order.ESTABLISHED
    assert report.push.status == order.NOT_CHECKED
    assert report.exit_code == 0


def test_evidence_first_is_violated(repo: Path) -> None:
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    commit(repo, {PROTOCOL: "rule"})
    report = run(repo)
    assert report.order.status == order.VIOLATED
    assert report.exit_code == 1


def test_one_early_file_violates_the_folder_but_not_a_later_file(repo: Path) -> None:
    commit(repo, {f"{EVIDENCE}/pilot.csv": "1\n"})
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/confirm.csv": "22\n33\n"})
    assert run(repo).order.status == order.VIOLATED
    assert run(repo, f"{EVIDENCE}/confirm.csv").order.status == order.ESTABLISHED


def test_a_moved_evidence_file_keeps_its_first_date(repo: Path) -> None:
    commit(repo, {"evidence/old.csv": "1\n2\n3\n"})
    commit(repo, {PROTOCOL: "rule"})
    (repo / EVIDENCE).mkdir(parents=True)
    git(repo, "mv", "evidence/old.csv", f"{EVIDENCE}/new.csv")
    git(repo, "commit", "-q", "-m", "move")
    assert run(repo).order.status == order.VIOLATED


def test_squash_merge_cannot_be_established_but_the_branch_can(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "study")
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    git(repo, "switch", "-q", "main")
    git(repo, "merge", "--squash", "study")
    git(repo, "commit", "-q", "-m", "squash")
    squashed = run(repo)
    assert squashed.order.status == order.UNKNOWN
    assert "squash" in squashed.order.reason
    assert squashed.exit_code == 2
    assert run(repo, ref="study").order.status == order.ESTABLISHED


def test_unrelated_lines_cannot_be_established(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "side")
    commit(repo, {PROTOCOL: "rule"})
    git(repo, "switch", "-q", "main")
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    git(repo, "merge", "-q", "--no-ff", "-m", "merge", "side")
    assert run(repo).order.status == order.UNKNOWN


def test_missing_paths_and_shallow_clones_cannot_be_established(
    repo: Path,
    tmp_path: Path,
) -> None:
    assert run(repo).order.status == order.UNKNOWN
    commit(repo, {PROTOCOL: "rule"})
    assert run(repo).order.status == order.UNKNOWN
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow))
    report = run(shallow)
    assert report.order.status == order.UNKNOWN
    assert "shallow" in report.order.reason


ROWS = "".join(f"case{i},1.0,2.0\n" for i in range(30))


def test_a_protocol_edited_in_the_evidence_commit_is_violated(repo: Path) -> None:
    commit(repo, {PROTOCOL: "threshold 1"})
    commit(repo, {PROTOCOL: "threshold 2", f"{EVIDENCE}/a.csv": ROWS})
    report = run(repo)
    assert report.order.status == order.ESTABLISHED
    assert report.text.status == order.VIOLATED
    assert report.exit_code == 1


@pytest.mark.parametrize("replacement", [None, "protocols/relaxed.json"])
def test_an_evidence_commit_that_removes_the_protocol_is_violated(
    repo: Path,
    replacement: str | None,
) -> None:
    commit(repo, {PROTOCOL: "threshold 1"})
    git(repo, "rm", "-q", PROTOCOL)
    files = {f"{EVIDENCE}/a.csv": ROWS}
    if replacement:
        files[replacement] = "threshold 2"
    commit(repo, files)
    report = run(repo)
    assert report.text.status == order.VIOLATED
    assert report.exit_code == 1


@pytest.mark.parametrize("when", ["before the evidence", "after the evidence"])
def test_a_protocol_removed_in_its_own_commit_cannot_be_established(
    repo: Path,
    when: str,
) -> None:
    commit(repo, {PROTOCOL: "threshold 1"})
    if when == "after the evidence":
        commit(repo, {f"{EVIDENCE}/a.csv": ROWS})
    git(repo, "rm", "-q", PROTOCOL)
    git(repo, "commit", "-q", "-m", "remove")
    if when == "before the evidence":
        commit(repo, {f"{EVIDENCE}/a.csv": ROWS})
    report = run(repo)
    assert report.text.status == order.UNKNOWN
    assert report.exit_code == 2


@pytest.mark.parametrize("when", ["before the evidence", "after it", "and reverted"])
def test_any_other_change_of_the_protocol_cannot_be_established(
    repo: Path,
    when: str,
) -> None:
    commit(repo, {PROTOCOL: "threshold 1"})
    if when == "before the evidence":
        commit(repo, {PROTOCOL: "threshold 2"})
    commit(repo, {f"{EVIDENCE}/a.csv": ROWS})
    if when != "before the evidence":
        commit(repo, {PROTOCOL: "threshold 2"})
    if when == "and reverted":
        commit(repo, {PROTOCOL: "threshold 1"})
    report = run(repo)
    assert report.text.status == order.UNKNOWN
    assert report.exit_code == 2


def test_a_new_file_that_resembles_an_older_one_is_not_traced_to_it(
    repo: Path,
) -> None:
    commit(repo, {"evidence/other/summary.csv": ROWS})
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/a.csv": ROWS.replace("case3,1.0", "case3,9.0")})
    assert run(repo).exit_code == 0


def test_a_protocol_renamed_after_the_evidence_keeps_its_first_date(
    repo: Path,
) -> None:
    commit(repo, {"protocols/draft.json": "p\nq\nr\n"})
    commit(repo, {f"{EVIDENCE}/a.csv": ROWS})
    git(repo, "mv", "protocols/draft.json", PROTOCOL)
    git(repo, "commit", "-q", "-m", "rename")
    report = run(repo)
    assert report.order.status == order.ESTABLISHED
    assert report.text.status == order.ESTABLISHED
    assert report.exit_code == 0


def test_evidence_that_a_merge_commit_introduces_is_seen(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "side")
    commit(repo, {"side": "1"})
    git(repo, "switch", "-q", "main")
    commit(repo, {"other": "1"})
    git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    commit(repo, {f"{EVIDENCE}/early.csv": ROWS}, "merge")
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/late.csv": "zz\nyy\n"})
    assert run(repo).order.status == order.VIOLATED


def test_a_rewritten_move_and_a_later_edit_are_noted(repo: Path) -> None:
    commit(repo, {"scratch/old.csv": ROWS})
    commit(repo, {PROTOCOL: "rule"})
    git(repo, "rm", "-q", "scratch/old.csv")
    commit(repo, {f"{EVIDENCE}/a.csv": "id;v\n1;2\n"})
    commit(repo, {f"{EVIDENCE}/a.csv": "id;v\n1;3\n"})
    notes = " | ".join(run(repo).notes)
    assert "also removed files" in notes
    assert "modified after" in notes


def test_without_a_branch_the_report_says_github_was_not_consulted(
    repo: Path,
) -> None:
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/a.csv": ROWS})
    report = run(repo)
    assert report.push.status == order.NOT_CHECKED
    assert "says nothing about pushes" in report.push.reason


def test_separate_pushes_are_established(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = commit(repo, {PROTOCOL: "rule"})
    second = commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    pushes(monkeypatch, first, second)
    report = run(repo, branch="study")
    assert report.push.status == order.ESTABLISHED
    assert "on branch study, at the paths given" in report.push.reason
    assert report.exit_code == 0


def test_one_push_of_both_is_violated(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commit(repo, {PROTOCOL: "rule"})
    head = commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    pushes(monkeypatch, head)
    report = run(repo, branch="study")
    assert report.order.status == order.ESTABLISHED
    assert report.push.status == order.VIOLATED
    assert report.exit_code == 1


def test_a_rebase_does_not_hide_the_earlier_protocol_push(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = git(repo, "rev-parse", "HEAD")
    first = commit(repo, {PROTOCOL: "rule"})
    git(repo, "reset", "-q", "--hard", base)
    commit(repo, {"README": "moved base"})
    commit(repo, {PROTOCOL: "rule"})
    second = commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    pushes(monkeypatch, first, second)
    assert run(repo, branch="study").push.status == order.ESTABLISHED


def test_evidence_moved_before_the_push_check_is_still_seen(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commit(repo, {PROTOCOL: "rule"})
    head = commit(repo, {"evidence/old.csv": "1\n2\n3\n"})
    (repo / EVIDENCE).mkdir(parents=True)
    git(repo, "mv", "evidence/old.csv", f"{EVIDENCE}/new.csv")
    git(repo, "commit", "-q", "-m", "move")
    pushes(monkeypatch, head, git(repo, "rev-parse", "HEAD"))
    assert run(repo, branch="study").push.status == order.VIOLATED


@pytest.mark.parametrize("heads", [[], ["0123456789" * 4]])
def test_an_unreadable_push_record_cannot_be_established(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    heads: list[str],
) -> None:
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})
    pushes(monkeypatch, *heads)
    report = run(repo, branch="study")
    assert report.push.status == order.UNKNOWN
    assert report.exit_code == 2


def test_without_gh_the_push_cannot_be_established(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commit(repo, {PROTOCOL: "rule"})
    commit(repo, {f"{EVIDENCE}/a.csv": "1\n"})

    def missing(*_: object) -> list[tuple[str, str]]:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(order, "push_events", missing)
    assert run(repo, branch="study").push.status == order.UNKNOWN
