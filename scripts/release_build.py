"""Build and verify local distributions with embedded source provenance."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import TYPE_CHECKING, Any
import zipfile

if TYPE_CHECKING or __package__:
    from .frozen_source import export_tree
    from .release_verify import verify_dist
else:
    from frozen_source import export_tree
    from release_verify import verify_dist

ROOT = Path(__file__).resolve().parents[1]
PROVENANCE = "_build_provenance.json"
SCHEMA = "ofb-build-provenance-v1"


def _version(source: bytes) -> str:
    """Read the literal version without importing package code."""
    tree = ast.parse(source)
    values = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
    ]
    if len(values) != 1 or not isinstance(values[0], ast.Constant):
        raise ValueError("expected one literal __version__ assignment")
    version = values[0].value
    if not isinstance(version, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9.!+_-]*",
        version,
    ):
        raise ValueError("invalid package version")
    return version


def _sha(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{40}", value):
        raise ValueError("git SHA must contain exactly 40 hexadecimal characters")
    return value.lower()


def _unique_zip(archive: zipfile.ZipFile, name: str) -> bytes:
    matches = [item for item in archive.infolist() if item.filename == name]
    if len(matches) != 1 or matches[0].is_dir():
        raise ValueError(f"wheel must contain exactly one {name}")
    return archive.read(matches[0])


def _unique_tar(archive: tarfile.TarFile, name: str) -> bytes:
    matches = [item for item in archive.getmembers() if item.name == name]
    if len(matches) != 1 or not matches[0].isfile():
        raise ValueError(f"sdist must contain exactly one regular {name}")
    stream = archive.extractfile(matches[0])
    if stream is None:
        raise ValueError(f"could not read {name}")
    with stream:
        return stream.read()


def verify_provenance(dist: Path, *, version: str, git_sha: str) -> dict[str, Any]:
    """Verify package metadata, embedded provenance and version in both archives."""
    sha = _sha(git_sha)
    report: dict[str, Any] = verify_dist(dist, expected_version=version, git_sha=sha)
    wheels, sdists = list(dist.glob("*.whl")), list(dist.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ValueError("expected exactly one wheel and one sdist")
    with zipfile.ZipFile(wheels[0]) as archive:
        wheel_provenance = _unique_zip(archive, f"openfreqbench/{PROVENANCE}")
        wheel_version = _unique_zip(archive, "openfreqbench/_version.py")
    with tarfile.open(sdists[0], "r:gz") as archive:
        roots = [
            item.name.split("/")[0]
            for item in archive.getmembers()
            if item.name.count("/") == 1 and item.name.endswith("/PKG-INFO")
        ]
        if len(roots) != 1:
            raise ValueError("expected one sdist root")
        prefix = f"{roots[0]}/src/openfreqbench"
        sdist_provenance = _unique_tar(archive, f"{prefix}/{PROVENANCE}")
        sdist_version = _unique_tar(archive, f"{prefix}/_version.py")
    expected = {"schema": SCHEMA, "version": version, "git_sha": sha}
    if wheel_provenance != sdist_provenance or json.loads(wheel_provenance) != expected:
        raise ValueError("embedded provenance mismatch")
    if _version(wheel_version) != version or _version(sdist_version) != version:
        raise ValueError("embedded version mismatch")
    return report


def _stage(root: Path, stage: Path, git_sha: str) -> str:
    version = _version((root / "src/openfreqbench/_version.py").read_bytes())
    for name in ("pyproject.toml", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
        source = root / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"expected regular distribution input: {name}")
        shutil.copy2(source, stage / name)
    package = stage / "src/openfreqbench"
    shutil.copytree(
        root / "src/openfreqbench",
        package,
        symlinks=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    if any(path.is_symlink() for path in package.rglob("*")):
        raise ValueError("distribution inputs must not contain symlinks")
    provenance = package / PROVENANCE
    if provenance.exists():
        raise ValueError("source tree already contains generated provenance")
    provenance.write_text(
        json.dumps(
            {"schema": SCHEMA, "version": version, "git_sha": _sha(git_sha)},
            sort_keys=True,
        )
        + "\n",
        encoding="utf8",
    )
    config = stage / "pyproject.toml"
    text = config.read_text(encoding="utf8")
    marker = '"recipes/*.yaml"]'
    if text.count(marker) != 1:
        raise ValueError("could not locate package data configuration")
    config.write_text(
        text.replace(marker, f'"recipes/*.yaml", "{PROVENANCE}"]'),
        encoding="utf8",
    )
    return version


def build_release(root: Path, output: Path, git_sha: str) -> dict[str, Any]:
    """Build in a temporary tree and copy verified artifacts to a fresh destination."""
    sha = _sha(git_sha)
    output = output.resolve()
    with tempfile.TemporaryDirectory(prefix="ofb-release-") as temporary:
        stage = Path(temporary) / "source"
        dist = Path(temporary) / "dist"
        stage.mkdir()
        version = _stage(root, stage, sha)
        subprocess.run(
            [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(dist)],
            cwd=stage,
            check=True,
        )
        report = verify_provenance(dist, version=version, git_sha=sha)
        artifacts = sorted([*dist.glob("*.whl"), *dist.glob("*.tar.gz")])
        output.mkdir(parents=True, exist_ok=True)
        if any((output / path.name).exists() for path in artifacts):
            raise ValueError("refusing to overwrite existing distribution artifacts")
        for path in artifacts:
            with path.open("rb") as source, (output / path.name).open("xb") as target:
                shutil.copyfileobj(source, target)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git-sha", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        # Never attribute uncommitted package files to the requested Git object.
        with tempfile.TemporaryDirectory(prefix="ofb-committed-") as temp:
            source = Path(temp) / "release"
            export_tree(
                ROOT,
                source,
                _sha(args.git_sha),
                (
                    "src/openfreqbench",
                    "pyproject.toml",
                    "README.md",
                    "LICENSE",
                    "THIRD_PARTY_NOTICES.md",
                ),
            )
            build_release(source, args.output, args.git_sha)
    except (
        OSError,
        ValueError,
        subprocess.CalledProcessError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
