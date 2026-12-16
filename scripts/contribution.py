"""Check branch names, pull request titles and Conventional Commit subjects."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess

TYPES = (
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
)
_TYPE = "|".join(TYPES)
HEADER = re.compile(
    rf"(?P<type>{_TYPE})(?:\((?P<scope>[a-z0-9]+(?:[./_-][a-z0-9]+)*)\))?"
    r"(?P<breaking>!)?: (?P<subject>\S(?:[^\r\n]*\S)?)",
)
BRANCH = re.compile(rf"(?:{_TYPE})/[a-z0-9]+(?:-[a-z0-9]+)*")
SHA = re.compile(r"[0-9a-f]{40}")


def check_branch(branch: str) -> None:
    """Validate the branch within the contributor's fork or origin."""
    if not BRANCH.fullmatch(branch):
        raise ValueError("use a branch such as feat/92-hybrid or fix/report-units")


def check_subject(subject: str, *, title: bool = False) -> None:
    """Require a scope on PR titles. It is optional on individual commits."""
    match = HEADER.fullmatch(subject)
    if not match or (title and not match["scope"]):
        raise ValueError("use type(scope): description, e.g. fix(cli): preserve units")
    if len(subject) > 100 or any(ord(c) < 32 for c in subject):
        raise ValueError(
            "use a single subject line of at most 100 printable characters",
        )


def check_message(text: str) -> None:
    """Read the first line of a commit message, including the optional body."""
    subject, _, rest = text.partition("\n")
    check_subject(subject)
    if rest and rest.splitlines()[0].strip() and not rest.startswith("#"):
        raise ValueError("separate the subject and body with a blank line")


def read_commits(base: str, head: str) -> list[tuple[str, str]]:
    """Read non-merge commits including full bodies without shell interpolation."""
    if not SHA.fullmatch(base) or not SHA.fullmatch(head) or head == "0" * 40:
        raise ValueError("expected full commit identifiers")
    # The first push of a topic branch has no previous revision.
    start = "origin/main" if base == "0" * 40 else base
    log = subprocess.check_output(
        [
            "git",
            "log",
            "--no-merges",
            "-z",
            "--format=%H%x00%B",
            f"{start}..{head}",
            "--",
        ],
    )
    fields = log.decode("utf-8").split("\0")
    if fields.pop() != "" or len(fields) % 2:
        raise ValueError("incomplete commit log")
    return list(zip(fields[::2], fields[1::2], strict=True))


def check_range(base: str, head: str) -> None:
    """Validate only the new commits in the proposed change."""
    for sha, message in read_commits(base, head):
        try:
            check_message(message)
        except ValueError as exc:
            raise ValueError(f"{sha[:12]}: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--message-file", type=Path)
    modes.add_argument("--branch")
    modes.add_argument("--title")
    modes.add_argument("--range", nargs=2, metavar=("BASE", "HEAD"))
    args = parser.parse_args()
    try:
        if args.message_file is not None:
            check_message(args.message_file.read_text(encoding="utf-8-sig"))
        elif args.branch is not None:
            check_branch(args.branch)
        elif args.title is not None:
            check_subject(args.title, title=True)
        else:
            check_range(*args.range)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
