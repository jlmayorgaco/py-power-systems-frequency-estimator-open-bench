"""Dry-run-safe version bump and supplied-tag consistency checks."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

_VERSION_LINE = re.compile(
    r'^[ \t]*__version__[ \t]*=[ \t]*"(?P<version>\d+\.\d+\.\d+(?:\.dev0)?)"[ \t]*$',
    re.MULTILINE,
)


def read_version(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf8")
    matches = [
        match for line in text.splitlines() if (match := _VERSION_LINE.fullmatch(line))
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly one __version__ = X.Y.Z[.dev0] line in {path}",
        )
    return matches[0].group("version"), text


def bumped_version(version: str, bump: str) -> str:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)\.dev0", version)
    if match is None:
        raise ValueError("version must use X.Y.Z.dev0; release tooling preserves .dev0")
    major, minor, patch = map(int, match.groups())
    if bump == "major":
        major, minor, patch = major + 1, 0, 0
    elif bump == "minor":
        minor, patch = minor + 1, 0
    elif bump == "patch":
        patch += 1
    else:
        raise ValueError("bump must be major, minor, or patch")
    return f"{major}.{minor}.{patch}.dev0"


def bump_version_file(
    path: Path,
    bump: str,
    *,
    dry_run: bool = True,
) -> tuple[str, str]:
    current, text = read_version(path)
    next_version = bumped_version(current, bump)
    new_text = _VERSION_LINE.sub(f'__version__ = "{next_version}"', text, count=1)
    if dry_run:
        return current, next_version
    temporary = path.with_name(path.name + ".release-tmp")
    try:
        temporary.write_text(new_text, encoding="utf8", newline="\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return current, next_version


def check_tag(tag: str, version: str) -> bool:
    return tag == f"v{version}"


def _version_path() -> Path:
    return Path(__file__).resolve().parents[1] / "src" / "openfreqbench" / "_version.py"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    bump_parser = commands.add_parser("bump")
    bump_parser.add_argument(
        "--bump",
        choices=("major", "minor", "patch"),
        required=True,
    )
    bump_parser.add_argument("--dry-run", action="store_true")
    tag_parser = commands.add_parser("check-tag")
    tag_parser.add_argument("tag")
    args = parser.parse_args(argv)
    try:
        version, _ = read_version(_version_path())
        if args.command == "check-tag":
            if not check_tag(args.tag, version):
                print(
                    f"tag/version mismatch: tag={args.tag!r}, package=v{version}",
                    file=sys.stderr,
                )
                return 1
            print(f"tag {args.tag} matches package version {version}")
            return 0
        current, next_version = bump_version_file(
            _version_path(),
            args.bump,
            dry_run=args.dry_run,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    action = "Would set" if args.dry_run else "Set"
    print(f"{action} src/openfreqbench/_version.py: {current} -> {next_version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
