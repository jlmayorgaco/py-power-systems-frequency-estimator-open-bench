"""Materialize selected tracked inputs at a full Git revision in a new directory."""

from __future__ import annotations

import io
from pathlib import Path
import re
import stat
import subprocess
import zipfile


def export_tree(root: Path, target: Path, commit: str, paths: tuple[str, ...]) -> None:
    if not re.fullmatch("[a-f0-9]{40}", commit) or not paths:
        raise ValueError("Expected a full Git commit and source paths")
    archive = subprocess.check_output(
        [
            "git",
            "-c",
            "core.autocrlf=false",
            "archive",
            "--format=zip",
            commit,
            "--",
            *paths,
        ],
        cwd=root,
    )
    target.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        if source.comment != commit.encode():
            raise ValueError("Expected a commit archive")
        for item in source.infolist():
            if item.is_dir():
                continue
            path = target / item.filename
            if (
                not path.resolve().is_relative_to(target.resolve())
                or stat.S_ISLNK(item.external_attr >> 16)
                or not any(
                    item.filename == p or item.filename.startswith(p + "/")
                    for p in paths
                )
            ):
                raise ValueError(f"Unexpected frozen input {item.filename}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as file:
                file.write(source.read(item))
