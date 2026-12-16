"""Render reviewable release notes from generated changelog and explicit contributors."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

_VERSION_HEADING = re.compile(
    r"^##\s+\[?(\d+\.\d+\.\d+(?:\.dev0)?)\]?(?:\([^\n]*\))?(?:\s|$)",
)


def _version_section(markdown: str, version: str) -> str | None:
    """Return only the requested release body, or None when it is absent."""
    lines = markdown.splitlines()
    matches = [
        i
        for i, line in enumerate(lines)
        if (match := _VERSION_HEADING.match(line)) and match.group(1) == version
    ]
    if len(matches) > 1:
        raise ValueError(f"duplicate changelog sections for {version}")
    if not matches:
        return None
    start = matches[0]
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    body = "\n".join(lines[start + 1 : end]).strip()
    # Reference definitions are often stored at the end of the changelog.
    used = {ref.casefold() for ref in re.findall(r"\[[^\]]+\]\[([^\]]+)\]", body)}
    definitions = []
    for line in lines:
        match = re.match(r"^\[([^\]]+)\]:\s*\S+", line)
        if match and match.group(1).casefold() in used and line not in body:
            definitions.append(line)
    return "\n\n".join(part for part in (body, "\n".join(definitions)) if part)


def _curated_sections(body: str) -> tuple[list[str], list[str]]:
    """Collect curated content while reserving contributor attribution for CI."""
    highlights: list[str] = []
    breaking: list[str] = []
    target = highlights
    for line in body.splitlines():
        if line.startswith("### "):
            title = line[4:].strip().casefold()
            target = breaking if "breaking" in title else highlights
            if "contributor" in title:
                target = []
        elif line.strip():
            target.append(line)
    return highlights, breaking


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
    curated_changelog: str | None = None,
) -> str:
    """Build standard Highlights, Breaking Changes, and Contributors sections."""
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:\.dev0)?", version):
        raise ValueError("version must use X.Y.Z with optional .dev0")
    auto_section = _version_section(changelog, version)
    if auto_section is not None:
        changelog = auto_section
    elif any(_VERSION_HEADING.match(line) for line in changelog.splitlines()):
        changelog = ""
    curated = (
        _version_section(curated_changelog, version)
        if curated_changelog is not None
        else None
    )
    if curated is not None:
        highlights, breaking = _curated_sections(curated)
        # Curated highlights must never hide an automatically detected API break.
        breaking = list(
            dict.fromkeys([*breaking, *_section(changelog, "Breaking Changes")]),
        )
    else:
        highlights = [
            *_section(changelog, "Added"),
            *_section(changelog, "Fixed"),
            *_section(changelog, "Changed"),
        ]
        breaking = _section(changelog, "Breaking Changes")
    handles: dict[str, str] = {}
    for item in contributors:
        person = item.strip().removeprefix("@")
        if not person:
            continue
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", person):
            raise ValueError("contributors must be GitHub handles")
        handles.setdefault(person.casefold(), person)
    people = [handles[key] for key in sorted(handles)]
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
    parser.add_argument("--curated-changelog", type=Path)
    parser.add_argument("--contributor", action="append", default=[])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        rendered = render_release_notes(
            args.changelog.read_text(encoding="utf8"),
            version=args.version,
            contributors=args.contributor,
            curated_changelog=(
                args.curated_changelog.read_text(encoding="utf8")
                if args.curated_changelog
                else None
            ),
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
