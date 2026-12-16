"""Exercise release staging and archive verification with local fixtures."""

import io
import json
from pathlib import Path
import tarfile
import zipfile

import pytest
from scripts import release_build as release

SHA = "a" * 40
VERSION = "0.2.0.dev0"


def _archives(
    dist: Path,
    provenance: bytes,
    version_source: bytes,
    *,
    sdist_provenance: bytes | None = None,
) -> None:
    dist.mkdir(parents=True, exist_ok=True)
    metadata = f"Name: openfreqbench\nVersion: {VERSION}\n".encode()
    with zipfile.ZipFile(
        dist / "openfreqbench-0.2.0.dev0-py3-none-any.whl",
        "w",
    ) as wheel:
        wheel.writestr("openfreqbench/_build_provenance.json", provenance)
        wheel.writestr("openfreqbench/_version.py", version_source)
        wheel.writestr("openfreqbench-0.2.0.dev0.dist-info/METADATA", metadata)
        wheel.writestr(
            "openfreqbench-0.2.0.dev0.dist-info/WHEEL",
            "Tag: py3-none-any\n",
        )
    with tarfile.open(dist / "openfreqbench-0.2.0.dev0.tar.gz", "w:gz") as sdist:
        files = {
            "PKG-INFO": metadata,
            "src/openfreqbench/_build_provenance.json": (
                provenance if sdist_provenance is None else sdist_provenance
            ),
            "src/openfreqbench/_version.py": version_source,
        }
        for name, data in files.items():
            item = tarfile.TarInfo(f"openfreqbench-0.2.0.dev0/{name}")
            item.size = len(data)
            sdist.addfile(item, io.BytesIO(data))


def _provenance() -> bytes:
    return json.dumps(
        {"schema": release.SCHEMA, "version": VERSION, "git_sha": SHA},
    ).encode()


def test_verify_provenance_checks_embedded_sha_and_version(tmp_path) -> None:
    _archives(tmp_path, _provenance(), f'__version__ = "{VERSION}"'.encode())
    report = release.verify_provenance(tmp_path, version=VERSION, git_sha=SHA)
    assert report["git_sha"] == SHA
    with pytest.raises(ValueError, match="provenance mismatch"):
        release.verify_provenance(tmp_path, version=VERSION, git_sha="b" * 40)
    with pytest.raises(ValueError, match="SHA"):
        release.verify_provenance(tmp_path, version=VERSION, git_sha="bad")
    with pytest.raises(ValueError, match="metadata mismatch"):
        release.verify_provenance(tmp_path, version="0.3.0", git_sha=SHA)


def test_verify_rejects_inconsistent_package_version(tmp_path) -> None:
    _archives(tmp_path, _provenance(), b'__version__ = "0.1.0"')
    with pytest.raises(ValueError, match="embedded version mismatch"):
        release.verify_provenance(tmp_path, version=VERSION, git_sha=SHA)


def test_verify_rejects_different_embedded_provenance(tmp_path) -> None:
    _archives(
        tmp_path,
        _provenance(),
        f'__version__ = "{VERSION}"'.encode(),
        sdist_provenance=_provenance().replace(SHA.encode(), b"b" * 40),
    )
    with pytest.raises(ValueError, match="provenance mismatch"):
        release.verify_provenance(tmp_path, version=VERSION, git_sha=SHA)


def test_build_stages_inputs_without_mutating_source(tmp_path, monkeypatch) -> None:
    root = tmp_path / "repo"
    package = root / "src/openfreqbench"
    package.mkdir(parents=True)
    (package / "_version.py").write_text(f'__version__ = "{VERSION}"', encoding="utf8")
    (package / "recipe.yaml").write_text("seed: 42\n", encoding="utf8")
    (root / "pyproject.toml").write_text(
        '[tool.setuptools.package-data]\n"openfreqbench" = ["recipes/*.yaml"]\n',
        encoding="utf8",
    )
    for name in ("README.md", "LICENSE", "THIRD_PARTY_NOTICES.md"):
        (root / name).write_text(name, encoding="utf8")

    def fake_build(command, *, cwd, check) -> None:
        assert command[1:4] == ["-m", "build", "--no-isolation"]
        assert check is True and cwd != root
        assert (cwd / "LICENSE").is_file()
        assert (cwd / "THIRD_PARTY_NOTICES.md").is_file()
        assert (cwd / "src/openfreqbench/recipe.yaml").is_file()
        assert release.PROVENANCE in (cwd / "pyproject.toml").read_text()
        staged = cwd / "src/openfreqbench"
        _archives(
            Path(command[-1]),
            (staged / release.PROVENANCE).read_bytes(),
            (staged / "_version.py").read_bytes(),
        )

    monkeypatch.setattr(release.subprocess, "run", fake_build)
    output = tmp_path / "dist"
    release.build_release(root, output, SHA)
    assert len(list(output.iterdir())) == 2
    assert not (package / release.PROVENANCE).exists()
    assert release.PROVENANCE not in (root / "pyproject.toml").read_text()
    with pytest.raises(ValueError, match="overwrite"):
        release.build_release(root, output, SHA)
