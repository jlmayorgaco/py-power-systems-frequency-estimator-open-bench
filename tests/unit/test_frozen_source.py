"""Distribution and historical studies must consume the requested Git object."""

from pathlib import Path
import shutil
import subprocess

import pytest
from scripts.frozen_source import export_tree


def test_full_commit_required(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="full Git"):
        export_tree(tmp_path, tmp_path / "tree", "HEAD", ("src",))


@pytest.mark.skipif(not shutil.which("git"), reason="Git archive requires Git")
def test_snapshot_ignores_dirty_and_untracked_files(tmp_path: Path) -> None:
    root = tmp_path / "fixture"
    root.mkdir()

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(root), *args],
            text=True,
        ).strip()

    git("init", "-q")
    (root / "src").mkdir()
    f = root / "src/model.py"
    f.write_bytes(b"f = 1\n")
    git("add", "src")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "test: freeze",
    )
    commit = git("rev-parse", "HEAD")
    f.write_bytes(b"f = 2\n")
    (root / "src/local.py").write_bytes(b"private")
    target = tmp_path / "tree"
    export_tree(root, target, commit, ("src",))
    assert (target / "src/model.py").read_bytes() == b"f = 1\n"
    assert not (target / "src/local.py").exists()
    with pytest.raises(FileExistsError):
        export_tree(root, target, commit, ("src",))
