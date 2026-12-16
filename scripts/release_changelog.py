"""Render Keep a Changelog Markdown from caller-supplied commit records.

Supply records via --commit SHA:MESSAGE or read a Git range with
--from-git BASE HEAD to include breaking changes in commit bodies.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING or __package__:
    from .contribution import HEADER, read_commits
else:
    from contribution import HEADER, read_commits

CommitKind = Literal["breaking", "added", "fixed", "changed"]
_SHA = re.compile(r"^[a-fA-F0-9]{7,64}$")


@dataclass(frozen=True)
class Change:
    sha: str
    kind: CommitKind
    subject: str
    breaking_note: str | None


def _parse_commit(sha: str, message: str) -> Change:
    if sha and not _SHA.fullmatch(sha):
        raise ValueError(f"invalid commit SHA: {sha!r}")
    lines = message.strip().splitlines()
    if not lines:
        raise ValueError("commit message cannot be empty")
    match = HEADER.fullmatch(lines[0].strip())
    if match is None:
        raise ValueError(f"not a Conventional Commit header: {lines[0]!r}")
    body = "\n".join(lines[1:])
    note_match = re.search(
        r"^BREAKING[ -]CHANGE:\s*(.+(?:\n(?:[ \t].*)?)*)",
        body,
        re.MULTILINE,
    )
    breaking_note = note_match.group(1).strip() if note_match else None
    is_breaking = bool(match.group("breaking") or breaking_note)
    commit_type = match.group("type")
    kind: CommitKind = (
        "breaking"
        if is_breaking
        else (
            "added"
            if commit_type == "feat"
            else "fixed" if commit_type in ("fix", "perf") else "changed"
        )
    )
    subject = match.group("subject").strip()
    if breaking_note:
        subject = f"{subject}: {breaking_note}"
    return Change(sha, kind, subject, breaking_note)


def render_changelog(
    commits: list[tuple[str, str]] | tuple[tuple[str, str], ...],
    *,
    version: str,
    release_date: date,
    previous_tag: str,
    repository_url: str,
) -> str:
    """Create a deterministic version section with grouped commit references."""
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:\.dev0)?", version):
        raise ValueError("version must use X.Y.Z with optional .dev0")
    if not previous_tag or not repository_url.startswith("https://"):
        raise ValueError("previous_tag and an HTTPS repository_url are required")
    changes = [_parse_commit(sha, message) for sha, message in commits]
    if len({change.sha for change in changes if change.sha}) != len(
        [change for change in changes if change.sha],
    ):
        raise ValueError("commit list contains duplicate SHAs")
    repository = repository_url.rstrip("/")
    groups: dict[CommitKind, list[Change]] = {
        "breaking": [],
        "added": [],
        "fixed": [],
        "changed": [],
    }
    for change in changes:
        groups[change.kind].append(change)
    titles: dict[CommitKind, str] = {
        "breaking": "Breaking Changes",
        "added": "Added",
        "fixed": "Fixed",
        "changed": "Changed",
    }
    lines = [f"## [{version}] - {release_date.isoformat()}"]
    for kind, title in titles.items():
        if not groups[kind]:
            continue
        lines.extend(("", f"### {title}"))
        for change in groups[kind]:
            subject = change.subject
            if change.sha:
                subject += f" ([{change.sha[:7]}]({repository}/commit/{change.sha}))"
            lines.append(f"- {subject}")
    target = (
        changes[0].sha
        if version.endswith(".dev0") and changes and changes[0].sha
        else f"v{version}"
    )
    lines.extend(
        (
            "",
            f"[{version}]: {repository}/compare/{previous_tag}...{target}",
        ),
    )
    if not changes:
        lines.insert(1, "\nNo user-facing changes were supplied.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--previous-tag", required=True)
    parser.add_argument("--repository", required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--commit", action="append", default=[], metavar="SHA:MESSAGE")
    source.add_argument("--from-git", nargs=2, metavar=("BASE", "HEAD"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    commits: list[tuple[str, str]] = []
    try:
        if args.from_git:
            commits = [
                (sha, message)
                for sha, message in read_commits(*args.from_git)
                if HEADER.fullmatch(message.partition("\n")[0])
            ]
        for raw in args.commit:
            sha, separator, message = raw.partition(":")
            if not separator:
                raise ValueError("--commit must have form SHA:MESSAGE")
            commits.append((sha.strip(), message.strip()))
        rendered = render_changelog(
            commits,
            version=args.version,
            release_date=args.date,
            previous_tag=args.previous_tag,
            repository_url=args.repository,
        )
    except ValueError as exc:
        parser.error(str(exc))
    if args.output:
        args.output.write_text(rendered, encoding="utf8", newline="\n")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
