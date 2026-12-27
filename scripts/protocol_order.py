"""Check that a study protocol preceded its evidence.

Usage, from the repository root::

    python scripts/protocol_order.py PROTOCOL EVIDENCE [EVIDENCE ...]
        [--ref REF] [--branch BRANCH] [--repo OWNER/NAME]

Three checks, from the history of ``REF`` and, with ``--branch``, from GitHub:

commit order
    The commit that added the protocol is a strict ancestor of every commit
    that added a file under an evidence path.
protocol text
    The protocol at each of those commits and at ``REF`` is the one first
    committed. An evidence commit that also edits or removes it is a violation.
    Any other change or absence cannot be judged from history.
separate push
    Only with ``--branch``: on that branch, at the paths given, the repository
    activity API shows the protocol in an earlier push than the evidence.
    Without ``--branch`` GitHub is not consulted, and exit 0 says nothing about
    what reached it.

Not seen: when a program ran or what was tried before the protocol; evidence
pushed on another branch or kept at another path; history that was rewritten
or squashed before ``REF``; a file moved and so heavily rewritten in one commit
that Git reports no rename (it is dated at the move, and a note says that the
commit also removed files); a change to an evidence file after it was added (a
note lists those commits). A push record that no longer reaches back to the
branch's creation can show two pushes as one. Commit dates are not used.

Exit code: 0 every check that ran is established, 1 one is violated, 2 one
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
    text: Verdict
    push: Verdict
    notes: tuple[str, ...] = ()

    @property
    def exit_code(self) -> int:
        found = {self.order.status, self.text.status, self.push.status}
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


def _additions(root: Path, ref: str, path: str) -> list[tuple[str, str]]:
    """``(commit, file)`` for each file added at or under ``path``, newest first.

    A merge counts only for files that none of its parents had.
    """
    out = _git(
        root,
        "-c",
        "core.quotepath=off",
        "log",
        "--topo-order",
        "--no-renames",
        "--diff-merges=combined",
        "--diff-filter=A",
        "--name-only",
        "--format=%x01%H",
        ref,
        "--",
        path,
    )
    found = []
    for block in out.split("\x01"):
        lines = [line for line in block.split("\n") if line]
        found += [(lines[0], name) for name in lines[1:]]
    return found


def _changes(root: Path, commit: str, kind: str) -> list[list[str]]:
    """Changed paths of one ``kind`` (R, D, M) against the first parent."""
    if not _git(root, "rev-parse", "--verify", "-q", f"{commit}^1", check=False):
        return []
    out = _git(
        root,
        "diff-tree",
        "-r",
        "-M",
        "-z",
        "--name-status",
        f"--diff-filter={kind}",
        f"{commit}^1",
        commit,
    )
    fields = iter(out.split("\0"))
    size = 2 if kind == "R" else 1
    return [[next(fields) for _ in range(size)] for status in fields if status]


def _origins(root: Path, commit: str, name: str) -> list[tuple[str, str]]:
    """Where a file added by ``commit`` was first written, as ``(commit, name)``.

    Only true renames are followed: the old path is removed by the commit that
    adds the new one. A new file that resembles another one is not traced.
    """
    for old, new in _changes(root, commit, "R"):
        if new == name:
            earlier = _additions(root, f"{commit}^1", old)
            found = [o for c, n in earlier for o in _origins(root, c, n)]
            return found or [(commit, name)]
    return [(commit, name)]


def _names(root: Path, ref: str, path: str) -> list[str]:
    """``path`` and every name it had before a true rename."""
    names = [path]
    for name in names:
        for commit, _ in _additions(root, ref, name):
            names += [
                old
                for old, new in _changes(root, commit, "R")
                if new == name and old not in names
            ]
    return names


def _earliest(root: Path, commits: list[str]) -> str:
    """The commit with the fewest ancestors."""
    return min(commits, key=lambda c: int(_git(root, "rev-list", "--count", c)))


def _blob(root: Path, commit: str, names: list[str]) -> str:
    """The protocol blob at ``commit`` under any of its names, or ""."""
    for name in names:
        blob = _git(
            root,
            "rev-parse",
            "-q",
            "--verify",
            f"{commit}:{name}",
            check=False,
        )
        if blob:
            return blob
    return ""


def _text_verdict(
    root: Path,
    ref: str,
    registered: str,
    blob: str,
    names: list[str],
    evidence: list[str],
) -> Verdict:
    """Compare the protocol in force at each evidence commit and after it."""
    doubt = None
    for commit in evidence:
        if not _is_ancestor(root, registered, commit):
            continue  # the commit order check covers evidence without it
        found = _blob(root, commit, names)
        if found == blob:
            continue
        touched = _git(root, "diff-tree", "-r", "--name-only", f"{commit}^1", commit)
        if set(names) & set(touched.split("\n")):
            verb = "changes" if found else "removes"
            return Verdict(
                VIOLATED,
                f"evidence commit {commit[:10]} also {verb} the protocol",
            )
        state = "is not the one committed" if found else "is missing; it was committed"
        doubt = doubt or Verdict(
            UNKNOWN,
            f"the protocol at evidence commit {commit[:10]} {state} at "
            f"{registered[:10]}; history cannot say whether that is valid",
        )
    if doubt:
        return doubt
    if not _blob(root, ref, names):
        return Verdict(
            UNKNOWN,
            f"the protocol is not at {ref} under the path given; if it was renamed, "
            "pass its current path",
        )
    log = _git(root, "log", "--format=%H", f"{registered}..{ref}", "--", *names)
    changed = [c[:10] for c in log.split() if _blob(root, c, names) not in (blob, "")]
    if changed:
        return Verdict(
            UNKNOWN,
            "the protocol text was changed after it was first committed: "
            + ", ".join(changed),
        )
    return Verdict(
        ESTABLISHED,
        f"the text committed at {registered[:10]} is unchanged at the evidence "
        f"commits and at {ref}",
    )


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
    branch: str,
    protocol_names: list[str],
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
        if protocol_at is None and _blob(root, head, protocol_names) == protocol_blob:
            protocol_at = index, time
        if evidence_at is None and (
            _git(root, "ls-tree", "-r", "--name-only", head, "--", *evidence_paths)
            or any(_is_ancestor(root, c, head) for c in evidence_commits)
        ):
            evidence_at = index, time
        if protocol_at and evidence_at:
            break
    where = f"on branch {branch}, at the paths given"
    if protocol_at and evidence_at:
        if protocol_at[0] < evidence_at[0]:
            return Verdict(
                ESTABLISHED,
                f"{where}, GitHub received the protocol at {protocol_at[1]} and "
                f"evidence later, at {evidence_at[1]}",
            )
        if protocol_at[0] == evidence_at[0]:
            return Verdict(
                VIOLATED,
                f"{where}, the protocol and evidence arrived in one push, at "
                f"{protocol_at[1]}",
            )
        return Verdict(
            VIOLATED,
            f"{where}, evidence reached GitHub at {evidence_at[1]}, before this "
            f"version of the protocol at {protocol_at[1]}",
        )
    missing = "the protocol" if not protocol_at else "the evidence"
    return Verdict(UNKNOWN, f"{where}, no recorded push contains {missing}")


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
    unchecked = Verdict(
        NOT_CHECKED,
        "GitHub was not consulted, so this says nothing about pushes; pass --branch",
    )
    try:
        if _git(root, "rev-parse", "--is-shallow-repository") == "true":
            raise ValueError("this is a shallow clone; run `git fetch --unshallow`")
        added = _additions(root, ref, protocol)
        if not added:
            raise ValueError(f"no commit in {ref} adds {protocol}")
        found: list[str] = []
        rewritten = []
        for path in evidence:
            files = _additions(root, ref, path)
            if not files:
                raise ValueError(f"no commit in {ref} adds anything at {path}")
            for commit, name in files:
                for origin, first_name in _origins(root, commit, name):
                    found.append(origin)
                    if _changes(root, origin, "D"):
                        rewritten.append(f"{origin[:10]} ({first_name})")
        origins = [o for c, n in added for o, _ in _origins(root, c, n)]
    except (OSError, ValueError) as error:
        verdict = Verdict(UNKNOWN, str(error))
        return Report(verdict, verdict, verdict if branch else unchecked)

    registered = _earliest(root, origins)
    names = _names(root, ref, protocol)
    found = list(dict.fromkeys(found))
    order = _commit_order(root, registered, found)
    blob = _blob(root, registered, names)
    text = _text_verdict(root, ref, registered, blob, names, found)

    notes = []
    if rewritten:
        notes.append(
            "evidence is dated at commits that also removed files; a file moved "
            "and rewritten would be older: " + ", ".join(dict.fromkeys(rewritten)),
        )
    modified = _git(
        root,
        "log",
        "--format=%h",
        "--no-renames",
        "--diff-filter=M",
        ref,
        "--",
        *evidence,
    ).split()
    if modified:
        notes.append(
            "evidence files were modified after they were added, by: "
            + ", ".join(modified),
        )
    held = _git(
        root,
        "diff-tree",
        "--root",
        "--no-commit-id",
        "--name-only",
        "-r",
        registered,
    ).split("\n")
    others = [name for name in held if "/protocols/" not in f"/{name}"]
    if others:
        notes.append(
            f"the protocol commit {registered[:10]} also holds {len(others)} "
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
                push = _push_order(
                    root,
                    events,
                    branch,
                    names,
                    blob,
                    evidence,
                    found,
                )
    return Report(order, text, push, tuple(notes))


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
    print(f"protocol text: {report.text.status}: {report.text.reason}")
    print(f"separate push: {report.push.status}: {report.push.reason}")
    for note in report.notes:
        print(f"note         : {note}")
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
