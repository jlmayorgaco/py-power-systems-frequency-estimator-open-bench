"""Verify locally built wheel/sdist metadata and write an artifact manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile
from typing import Any
import zipfile


def _wheel_metadata(path: Path) -> tuple[str, str, str]:
    with zipfile.ZipFile(path) as archive:
        names = [
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        ]
        wheels = [
            name for name in archive.namelist() if name.endswith(".dist-info/WHEEL")
        ]
        if len(names) != 1 or len(wheels) != 1:
            raise ValueError(
                f"wheel must contain exactly one METADATA and WHEEL: {path.name}",
            )
        metadata = archive.read(names[0]).decode("utf8")
        wheel = archive.read(wheels[0]).decode("utf8")
    name = _header(metadata, "Name")
    version = _header(metadata, "Version")
    tag = _header(wheel, "Tag")
    return name, version, tag


def _header(text: str, name: str) -> str:
    matches = re.findall(
        rf"^{re.escape(name)}:\s*(.+)$",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if len(matches) != 1:
        raise ValueError(f"metadata must contain exactly one {name} field")
    return str(matches[0]).strip()


def _sdist_metadata(path: Path) -> tuple[str, str]:
    with tarfile.open(path, "r:gz") as archive:
        names = [
            name
            for name in archive.getnames()
            if name.endswith("/PKG-INFO") and name.count("/") == 1
        ]
        if len(names) != 1:
            raise ValueError(f"sdist must contain exactly one PKG-INFO: {path.name}")
        stream = archive.extractfile(names[0])
        if stream is None:
            raise ValueError(f"could not read PKG-INFO from {path.name}")
        metadata = stream.read().decode("utf8")
    return _header(metadata, "Name"), _header(metadata, "Version")


def verify_dist(
    dist_dir: Path,
    *,
    expected_version: str,
    git_sha: str | None = None,
    tag: str | None = None,
) -> dict[str, Any]:
    """Check built artifacts and return hashes without contacting GitHub/Git."""
    dist_dir = Path(dist_dir)
    if not dist_dir.is_dir():
        raise ValueError(f"distribution directory does not exist: {dist_dir}")
    if tag is not None and tag != f"v{expected_version}":
        raise ValueError(
            f"tag/version mismatch: tag={tag!r}, package=v{expected_version}",
        )
    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if not wheels or not sdists:
        raise ValueError(
            "distribution directory must contain at least one wheel and one sdist",
        )
    artifacts: list[dict[str, str]] = []
    for wheel in wheels:
        name, version, tag_value = _wheel_metadata(wheel)
        if name != "openfreqbench" or version != expected_version:
            raise ValueError(
                f"wheel metadata mismatch in {wheel.name}: {name} {version}",
            )
        if tag_value != "py3-none-any":
            raise ValueError(
                f"expected universal pure-Python wheel, got tag {tag_value!r}",
            )
        artifacts.append(
            {"filename": wheel.name, "kind": "wheel", "sha256": _sha256(wheel)},
        )
    for sdist in sdists:
        name, version = _sdist_metadata(sdist)
        if name != "openfreqbench" or version != expected_version:
            raise ValueError(
                f"sdist metadata mismatch in {sdist.name}: {name} {version}",
            )
        artifacts.append(
            {"filename": sdist.name, "kind": "sdist", "sha256": _sha256(sdist)},
        )
    return {
        "schema": "ofb-release-artifacts-v1",
        "package": "openfreqbench",
        "version": expected_version,
        "git_sha": git_sha,
        "tag_checked": tag,
        "artifacts": artifacts,
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist_dir", type=Path)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--git-sha")
    parser.add_argument("--tag")
    parser.add_argument("--manifest", type=Path, default=Path("release-artifacts.json"))
    args = parser.parse_args(argv)
    try:
        report = verify_dist(
            args.dist_dir,
            expected_version=args.expected_version,
            git_sha=args.git_sha,
            tag=args.tag,
        )
        args.manifest.write_text(
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf8",
        )
    except (OSError, ValueError, zipfile.BadZipFile, tarfile.TarError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
