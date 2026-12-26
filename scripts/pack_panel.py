"""Build the deterministic, minimal Pyodide P03 panel payload."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openfreqbench.application.panel_protocol import MODULES, REV
from openfreqbench.runners.panel import source

LICENSE_REV = "9ab28b51445a8658b00b5e751ec67cab8fae348b"
ROOT = Path(__file__).resolve().parents[1]
PANEL_DIR = ROOT / "web" / "panel"


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        stderr=subprocess.PIPE,
    )


def _verified_license(repo: Path) -> bytes:
    # The license's source-bearing commit must have exactly the same estimator
    # blobs as the panel revision that `source()` verifies.
    names = (
        _git(repo, "ls-tree", "-r", "--name-only", REV, "src/estimators")
        .decode()
        .splitlines()
    )
    for name in names:
        if name.endswith(".py") and _git(repo, "show", f"{LICENSE_REV}:{name}") != _git(
            repo,
            "show",
            f"{REV}:{name}",
        ):
            raise ValueError(f"Estimator source differs at license commit: {name}")
    return _git(repo, "show", f"{LICENSE_REV}:LICENSE")


def build(repo: Path, output: Path) -> Path:
    repo = repo.resolve()
    output = output.resolve()
    with tempfile.TemporaryDirectory(prefix="ofb-panel-pack-") as temp:
        staging = Path(temp) / "verified"
        staging.mkdir()
        specs = source(repo, staging)
        if len(specs) != 16 or any(
            set(s) != {"estimator", "estimator_class", "defaults"} for s in specs
        ):
            raise ValueError("Expected the frozen 16-method panel")
        license_data = _verified_license(repo)
        entries: dict[str, bytes] = {
            "runtime.py": (PANEL_DIR / "runtime.py").read_bytes(),
            "hot233.py": (PANEL_DIR / "hot233.py").read_text(encoding="utf8").encode(),
            "coefficients233.py": (PANEL_DIR / "coefficients233.py")
            .read_text(encoding="utf8")
            .encode(),
            "panel_signals.py": (
                ROOT / "src/openfreqbench/application/panel_signals.py"
            )
            .read_text(encoding="utf8")
            .encode(),
            "panel_metrics.py": (ROOT / "src/openfreqbench/metrics/panel.py")
            .read_text(encoding="utf8")
            .encode(),
            "specs.json": (
                json.dumps(specs, sort_keys=True, separators=(",", ":")) + "\n"
            ).encode(),
            "LICENSE": license_data,
        }
        estimator_dir = staging / "estimators"
        init = estimator_dir / "__init__.py"
        if not init.is_file():
            raise ValueError("Pinned estimator package initializer is missing")
        entries["estimators/__init__.py"] = init.read_bytes()
        allowed = set(MODULES) | {"base", "common"}
        for path in sorted(estimator_dir.glob("*.py")):
            if path.stem in allowed:
                entries[f"estimators/{path.name}"] = path.read_bytes()
        missing = {f"estimators/{module}.py" for module in MODULES} - entries.keys()
        if missing:
            raise ValueError(f"Missing frozen estimator modules: {sorted(missing)}")
        # Validate the archive namespace before writing anything.
        for name in entries:
            p = PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts or "\\" in name:
                raise ValueError(f"Unsafe archive path: {name}")
        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in sorted(entries.items()):
                info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(
                    info,
                    data,
                    compress_type=ZIP_DEFLATED,
                    compresslevel=9,
                )
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        required=True,
        type=Path,
        help="paper-P03 Git checkout",
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    path = build(args.repo, args.output)
    print(f"Wrote {path} ({hashlib.sha256(path.read_bytes()).hexdigest()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
