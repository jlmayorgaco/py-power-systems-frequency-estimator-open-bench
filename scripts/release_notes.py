"""Render reviewable release notes from generated changelog and explicit contributors."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys


def _section(markdown: str, title: str) -> list[str]:
    lines = markdown.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.strip() == f"### {title}"),
        None,
    )
    if start is None:
        return []
    output: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith(("### ", "## ")):
            break
        if line.startswith("- "):
            output.append(line)
    return output


def render_release_notes(
    changelog: str,
    *,
    version: str,
    contributors: list[str] | tuple[str, ...] = (),
) -> str:
    """Build standard Highlights, Breaking Changes, and Contributors sections."""
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:\.dev0)?", version):
        raise ValueError("version must use X.Y.Z with optional .dev0")
    highlights = [
        *_section(changelog, "Added"),
        *_section(changelog, "Fixed"),
        *_section(changelog, "Changed"),
    ]
    breaking = _section(changelog, "Breaking Changes")
    people = sorted(
        {item.strip().lstrip("@") for item in contributors if item.strip()},
        key=str.casefold,
    )
    if any(not re.fullmatch(r"[A-Za-z0-9-]{1,39}", person) for person in people):
        raise ValueError("contributors must be GitHub handles")
    lines = [f"## OpenFreqBench {version}", "", "### Highlights"]
    lines.extend(highlights or ["- No highlights were supplied."])
    lines.extend(("", "### Breaking Changes"))
    lines.extend(breaking or ["- None supplied."])
    lines.extend(("", "### Contributors"))
    lines.extend([f"- @{person}" for person in people] or ["- None listed."])
    lines.extend(
        (
            "",
            "### Full Changelog",
            changelog.strip() or "No changelog section supplied.",
        ),
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--changelog", type=Path, required=True)
    parser.add_argument("--contributor", action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        rendered = render_release_notes(
            args.changelog.read_text(encoding="utf8"),
            version=args.version,
            contributors=args.contributor,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.output:
        args.output.write_text(rendered, encoding="utf8", newline="\n")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
