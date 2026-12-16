"""Release artifact verification is offline and checks embedded metadata."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
import tarfile
import zipfile

import pytest
from scripts.release_gate import verify_candidate
from scripts.release_verify import verify_dist


def _artifacts(directory: Path, *, version: str = "0.2.0.dev0") -> None:
    embedded = {
        "_version.py": f'__version__ = "{version}"\n'.encode(),
        "_build_provenance.json": json.dumps(
            {
                "schema": "ofb-build-provenance-v1",
                "version": version,
                "git_sha": "a" * 40,
            },
        ).encode(),
    }
    wheel = directory / f"openfreqbench-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, data in embedded.items():
            archive.writestr(f"openfreqbench/{name}", data)
        archive.writestr(
            f"openfreqbench-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: openfreqbench\nVersion: {version}\n",
        )
        archive.writestr(
            f"openfreqbench-{version}.dist-info/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
    sdist = directory / f"openfreqbench-{version}.tar.gz"
    content = (
        f"Metadata-Version: 2.1\nName: openfreqbench\nVersion: {version}\n".encode()
    )
    with tarfile.open(sdist, "w:gz") as archive:
        info = tarfile.TarInfo(f"openfreqbench-{version}/PKG-INFO")
        info.size = len(content)
        archive.addfile(info, BytesIO(content))
        for name, data in embedded.items():
            info = tarfile.TarInfo(f"openfreqbench-{version}/src/openfreqbench/{name}")
            info.size = len(data)
            archive.addfile(info, BytesIO(data))


def test_verify_checks_wheel_sdist_tag_and_hashes(tmp_path: Path) -> None:
    _artifacts(tmp_path)
    report = verify_dist(
        tmp_path,
        expected_version="0.2.0.dev0",
        git_sha="a" * 40,
        tag="v0.2.0.dev0",
    )
    assert report["version"] == "0.2.0.dev0"
    assert report["git_sha"] == "a" * 40
    assert {row["kind"] for row in report["artifacts"]} == {"wheel", "sdist"}
    assert all(len(row["sha256"]) == 64 for row in report["artifacts"])


def test_verify_fails_on_version_tag_or_artifact_mismatch(tmp_path: Path) -> None:
    _artifacts(tmp_path)
    with pytest.raises(ValueError, match="tag/version mismatch"):
        verify_dist(tmp_path, expected_version="0.2.0.dev0", tag="v0.2.0")
    with pytest.raises(ValueError, match="metadata mismatch"):
        verify_dist(tmp_path, expected_version="0.3.0.dev0")


def test_verify_requires_both_artifact_types(tmp_path: Path) -> None:
    (tmp_path / "only.txt").write_text("placeholder", encoding="utf8")
    with pytest.raises(ValueError, match="wheel and one sdist"):
        verify_dist(tmp_path, expected_version="0.2.0.dev0")


def test_draft_gate_matches_tag_commit_and_all_checksums(tmp_path):
    commit = "a" * 40
    _artifacts(tmp_path, version="0.2.0")
    manifest = verify_dist(
        tmp_path,
        expected_version="0.2.0",
        git_sha=commit,
        tag="v0.2.0",
    )
    draft = {"git_sha": commit, "notes_markdown": "Notes", "version": "0.2.0"}
    for name, content in {
        "release-artifacts.json": json.dumps(manifest),
        "CHANGELOG.md": "Changes",
        "release-notes-draft.md": "Notes",
        "release-draft.json": json.dumps(draft),
        "openfreqbench.cdx.json": "{}",
    }.items():
        (tmp_path / name).write_text(content, encoding="utf8")
    digests = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  dist/{p.name}"
        for p in tmp_path.iterdir()
    ]
    (tmp_path / "SHA256SUMS").write_text("\n".join(digests), encoding="utf8")
    verify_candidate(tmp_path, "v0.2.0", commit)
    with pytest.raises(ValueError, match="manifest"):
        verify_candidate(tmp_path, "v0.2.0", "b" * 40)
    with pytest.raises(ValueError, match="stable"):
        verify_candidate(tmp_path, "v0.2.0.dev0", commit)
    (tmp_path / "CHANGELOG.md").write_text("tampered", encoding="utf8")
    with pytest.raises(ValueError, match="checksum"):
        verify_candidate(tmp_path, "v0.2.0", commit)
    (tmp_path / "unexpected").touch()
    with pytest.raises(ValueError, match="Unexpected"):
        verify_candidate(tmp_path, "v0.2.0", commit)
