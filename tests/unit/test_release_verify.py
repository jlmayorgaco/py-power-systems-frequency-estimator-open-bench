"""Release artifact verification is offline and checks embedded metadata."""

from io import BytesIO
from pathlib import Path
import tarfile
import zipfile

import pytest
from scripts.release_verify import verify_dist


def _artifacts(directory: Path, *, version: str = "0.2.0.dev0") -> None:
    wheel = directory / f"openfreqbench-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            "openfreqbench-0.2.0.dev0.dist-info/METADATA",
            f"Metadata-Version: 2.1\nName: openfreqbench\nVersion: {version}\n",
        )
        archive.writestr(
            "openfreqbench-0.2.0.dev0.dist-info/WHEEL",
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
