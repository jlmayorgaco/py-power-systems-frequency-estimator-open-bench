"""Check that a study protocol preceded its evidence.

Usage, from the repository root::

    python scripts/protocol_order.py PROTOCOL EVIDENCE [EVIDENCE ...]
        [--ref REF] [--branch BRANCH] [--repo OWNER/NAME]

Commit order comes from the history of ``REF``: the commit that added the
protocol must be a strict ancestor of every commit that added a file under an
evidence path. With ``--branch`` the GitHub repository activity API also shows
whether the protocol reached GitHub in an earlier push than the evidence.

Neither check shows when a program ran. Someone can measure first and commit
the protocol before the results, and Git cannot tell. Commit dates are not
used.

Exit code: 0 every requested check is established, 1 one is violated, 2 one
cannot be established.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys

ESTABLISHED = "ESTABLISHED"
VIOLATED = "VIOLATED"
UNKNOWN = "CANNOT BE ESTABLISHED"
NOT_CHECKED = "NOT CHECKED"


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str


@dataclass(frozen=True)
class Report:
    order: Verdict
    push: Verdict
    notes: tuple[str, ...] = ()

    @property
    def exit_code(self) -> int:
        found = {self.order.status, self.push.status}
        return 1 if VIOLATED in found else 2 if UNKNOWN in found else 0


def _git(root: Path, *args: str, check: bool = True) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if check and done.returncode:
        raise ValueError(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout.strip() if not done.returncode else ""


def _is_ancestor(root: Path, first: str, second: str) -> bool:
    command = ["git", "-C", str(root), "merge-base", "--is-ancestor", first, second]
    return subprocess.run(command, capture_output=True).returncode == 0


def _adding_commits(root: Path, ref: str, path: str) -> list[str]:
    """Commits that added a file at or under ``path``, newest first."""
    log = ("log", "--topo-order", "--no-renames", "--diff-filter=A", "--format=%H")
    return _git(root, *log, ref, "--", path).split()


def _evidence_commits(root: Path, ref: str, path: str) -> list[str]:
    """Additions under ``path``, following each present file through renames.

    A moved file is dated where it was first written, not where it was moved.
    """
    commits = _adding_commits(root, ref, path)
    for name in _git(root, "ls-tree", "-r", "--name-only", ref, "--", path).split("\n"):
        if not name:
            continue
        history = _git(root, "log", "--follow", "--format=%H", ref, "--", name)
        commits += history.split()[-1:]
    return list(dict.fromkeys(commits))


def _commit_order(root: Path, protocol: str, evidence: list[str]) -> Verdict:
    short = protocol[:10]
    before = [c for c in evidence if c != protocol and _is_ancestor(root, c, protocol)]
    if before:
        return Verdict(
            VIOLATED,
            f"evidence commit {before[0][:10]} is an ancestor of the protocol commit "
            f"{short}: it existed before the protocol did",
        )
    if protocol in evidence:
        return Verdict(
            UNKNOWN,
            f"commit {short} adds both the protocol and evidence, so this history "
            "holds no order between them. A squash merge does this: repeat the "
            "check with --ref set to the pull request head (refs/pull/N/head)",
        )
    apart = [c for c in evidence if not _is_ancestor(root, protocol, c)]
    if apart:
        return Verdict(
            UNKNOWN,
            f"evidence commit {apart[0][:10]} and protocol commit {short} are on "
            "unrelated lines of history",
        )
    return Verdict(
        ESTABLISHED,
        f"protocol commit {short} is a strict ancestor of all {len(evidence)} "
        "commit(s) that added evidence",
    )


def push_events(root: Path, repo: str | None, branch: str) -> list[tuple[str, str]]:
    """Return ``(timestamp, head sha)`` for each push GitHub recorded on a branch."""
    target = f"repos/{repo or '{owner}/{repo}'}/activity"
    done = subprocess.run(
        [
            "gh",
            "api",
            "--paginate",
            f"{target}?ref=refs/heads/{branch}&per_page=100",
            "-q",
            ".[] | [.timestamp, .after] | @tsv",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if done.returncode:
        raise OSError(done.stderr.strip() or "gh api failed")
    rows = (line.split("\t") for line in done.stdout.splitlines() if line)
    # A deleted branch reports an all-zero head.
    return sorted((time, head) for time, head in rows if head.strip("0"))


def _push_order(
    root: Path,
    events: list[tuple[str, str]],
    protocol_path: str,
    protocol_blob: str,
    evidence_paths: list[str],
    evidence_commits: list[str],
) -> Verdict:
    """Compare the first pushes whose tree holds the protocol and the evidence.

    A push holds the evidence if its tree has a file under an evidence path, so
    a later rebase does not hide it, or if it contains a commit that added
    evidence, so a later move does not.
    """
    protocol_at: tuple[int, str] | None = None
    evidence_at: tuple[int, str] | None = None
    for index, (time, head) in enumerate(events):
        if not _git(root, "cat-file", "-t", head, check=False):
            return Verdict(
                UNKNOWN,
                f"the head {head[:10]} pushed at {time} is not in this clone; run "
                f"`git fetch origin {head}` and repeat",
            )
        blob = _git(root, "rev-parse", f"{head}:{protocol_path}", check=False)
        if protocol_at is None and blob == protocol_blob:
            protocol_at = index, time
        if evidence_at is None and (
            _git(root, "ls-tree", "-r", "--name-only", head, "--", *evidence_paths)
            or any(_is_ancestor(root, c, head) for c in evidence_commits)
        ):
            evidence_at = index, time
        if protocol_at and evidence_at:
            break
    if protocol_at and evidence_at:
        if protocol_at[0] < evidence_at[0]:
            return Verdict(
                ESTABLISHED,
                f"GitHub received the protocol at {protocol_at[1]} and evidence "
                f"later, at {evidence_at[1]}",
            )
        if protocol_at[0] == evidence_at[0]:
            return Verdict(
                VIOLATED,
                f"the protocol and evidence arrived in one push, at {protocol_at[1]}",
            )
        return Verdict(
            VIOLATED,
            f"evidence reached GitHub at {evidence_at[1]}, before this version of "
            f"the protocol at {protocol_at[1]}",
        )
    missing = "the protocol" if not protocol_at else "the evidence"
    return Verdict(UNKNOWN, f"no recorded push of this branch contains {missing}")


def check(
    root: Path,
    protocol: str,
    evidence: list[str],
    *,
    ref: str = "HEAD",
    branch: str | None = None,
    repo: str | None = None,
) -> Report:
    """Check one study. Paths are relative to the repository root."""
    unchecked = Verdict(NOT_CHECKED, "pass --branch to compare push times")
    try:
        if _git(root, "rev-parse", "--is-shallow-repository") == "true":
            raise ValueError("this is a shallow clone; run `git fetch --unshallow`")
        added = _adding_commits(root, ref, protocol)
        if not added:
            raise ValueError(f"no commit in {ref} adds {protocol}")
        found: list[str] = []
        for path in evidence:
            commits = _evidence_commits(root, ref, path)
            if not commits:
                raise ValueError(f"no commit in {ref} adds anything at {path}")
            found += commits
    except (OSError, ValueError) as error:
        verdict = Verdict(UNKNOWN, str(error))
        return Report(verdict, verdict if branch else unchecked)

    first_protocol = added[-1]
    found = list(dict.fromkeys(found))
    order = _commit_order(root, first_protocol, found)
    # The earliest evidence commit: the one with the fewest ancestors.
    earliest = min(found, key=lambda c: int(_git(root, "rev-list", "--count", c)))
    # The version in force at the earliest evidence, else the first version.
    blob = _git(root, "rev-parse", f"{earliest}:{protocol}", check=False) or _git(
        root,
        "rev-parse",
        f"{first_protocol}:{protocol}",
    )

    notes = []
    log = _git(root, "log", "--format=%h", f"{earliest}..{ref}", "--", protocol)
    changed = [c for c in log.split() if not first_protocol.startswith(c)]
    if changed:
        notes.append(
            "the protocol file changed after the first evidence: " + ", ".join(changed),
        )
    files = _git(
        root,
        "diff-tree",
        "--root",
        "--no-commit-id",
        "--name-only",
        "-r",
        first_protocol,
    ).split("\n")
    others = [name for name in files if "/protocols/" not in f"/{name}"]
    if others:
        notes.append(
            f"the protocol commit {first_protocol[:10]} also holds {len(others)} "
            f"file(s) outside a protocols folder, such as {others[0]}",
        )

    push = unchecked
    if branch:
        try:
            events = push_events(root, repo, branch)
        except OSError as error:
            push = Verdict(UNKNOWN, f"the activity API could not be read: {error}")
        else:
            if not events:
                push = Verdict(UNKNOWN, f"GitHub records no push of {branch}")
            else:
                push = _push_order(root, events, protocol, blob, evidence, found)
    return Report(order, push, tuple(notes))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("protocol")
    parser.add_argument("evidence", nargs="+")
    parser.add_argument("--ref", default="HEAD", help="history to read")
    parser.add_argument("--branch", help="pushed branch, to compare push times")
    parser.add_argument("--repo", help="OWNER/NAME; default: the current repository")
    args = parser.parse_args(argv)
    report = check(
        Path.cwd(),
        args.protocol,
        args.evidence,
        ref=args.ref,
        branch=args.branch,
        repo=args.repo,
    )
    print(f"commit order : {report.order.status}: {report.order.reason}")
    print(f"separate push: {report.push.status}: {report.push.reason}")
    for note in report.notes:
        print(f"note         : {note}")
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
