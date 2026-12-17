"""Local restart records. One writer publishes a complete scenario and seed at a time."""

from __future__ import annotations

from importlib import metadata
import json
from pathlib import Path
import platform
from typing import Any

from openfreqbench.application.identity import digest
from openfreqbench.io.trace_store import file_hash, new_directory, write_json

Row = dict[str, Any]


def _version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _external(path: Path | None) -> str | None:
    if path is None:
        return None
    return file_hash(path) if path.is_file() else "missing"


class MatrixCheckpoint:
    """Reject stale plans and corrupt records. Never import or execute saved state."""

    def __init__(
        self,
        root: Path,
        plan: Row,
        playback: Path | None,
        weights: Path | None,
    ):
        self.root = root
        self.sources = (playback, weights)
        package = Path(__file__).resolve().parents[1]
        code = digest(
            {
                f.relative_to(package).as_posix(): file_hash(f)
                for f in sorted(package.rglob("*.py"))
            },
        )
        identity = dict(
            schema="ofb-matrix-restart-v1",
            plan=plan,
            code=code,
            python=platform.python_version(),
            machine=platform.machine(),
            system=platform.system(),
            dependencies={
                n: _version(n)
                for n in ("numpy", "scipy", "pandas", "threadpoolctl", "torch")
            },
            external=[_external(f) for f in self.sources],
        )
        self.external = identity["external"]
        self.key = digest(identity)
        if (root / "invalid.json").exists():
            raise ValueError("Checkpoint invalidated by changing external inputs")
        if root.is_symlink():
            raise ValueError("Expected a local checkpoint directory")
        if root.exists():
            manifest = root / "identity.json"
            if (
                not manifest.is_file()
                or digest(json.loads(manifest.read_text(encoding="utf-8"))) != self.key
            ):
                raise ValueError(
                    "Incompatible checkpoint. Use a new directory for changed inputs, plan, code or runtime.",
                )
        else:
            with new_directory(root) as stage:
                write_json(stage / "identity.json", identity)

    def verify_sources(self) -> None:
        if self.external != [_external(f) for f in self.sources]:
            write_json(self.root / "invalid.json", {"reason": "external input changed"})
            raise ValueError(
                "External input changed during evaluation. Discard this checkpoint.",
            )

    def _path(self, scenario: str, seed: int) -> Path:
        return self.root / digest([self.key, scenario, seed])

    def read(self, scenario: str, seed: int) -> list[Row] | None:
        path = self._path(scenario, seed)
        if not path.exists():
            return None
        data = json.loads((path / "group.json").read_text(encoding="utf-8"))
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("rows"), list)
            or data.get("sha256") != digest([path.name, data["rows"]])
        ):
            raise ValueError("Corrupt checkpoint group")
        rows: list[Row] = data["rows"]
        return rows

    def save(self, scenario: str, seed: int, rows: list[Row]) -> None:
        path = self._path(scenario, seed)
        with new_directory(path) as stage:
            write_json(
                stage / "group.json",
                dict(rows=rows, sha256=digest([path.name, rows])),
            )
