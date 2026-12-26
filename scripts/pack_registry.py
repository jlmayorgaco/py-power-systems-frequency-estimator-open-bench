"""Build the deterministic NumPy-only OpenFreqBench registry Pyodide bundle."""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "docs/next/protocols/catalog238.json"
SRC = ROOT / "src"


def _source_closure() -> list[Path]:
    pending = ["openfreqbench.estimators.registry", "openfreqbench.scenarios.matrix"]
    modules: set[str] = set()
    while pending:
        module = pending.pop()
        if module in modules:
            continue
        modules.add(module)
        path = SRC.joinpath(*module.split(".")).with_suffix(".py")
        if not path.is_file():
            path = SRC.joinpath(*module.split("."), "__init__.py")
        if not path.is_file():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [item.name for item in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    package = module.rpartition(".")[0]
                    base = importlib.util.resolve_name(
                        "." * node.level + (node.module or ""),
                        package,
                    )
                else:
                    base = node.module or ""
                targets = [base] if base else []
                targets.extend(f"{base}.{item.name}" for item in node.names if base)
            for target in targets:
                if target == "openfreqbench" or target.startswith("openfreqbench."):
                    candidate = SRC.joinpath(*target.split(".")).with_suffix(".py")
                    package_init = SRC.joinpath(*target.split("."), "__init__.py")
                    if candidate.is_file() or package_init.is_file():
                        pending.append(target)
                        parent = target.rpartition(".")[0]
                        while parent:
                            pending.append(parent)
                            parent = parent.rpartition(".")[0]
    paths = set()
    for module in modules:
        file = SRC.joinpath(*module.split(".")).with_suffix(".py")
        if file.is_file():
            paths.add(file)
        parent = SRC.joinpath(*module.split(".")[:-1])
        while parent != SRC:
            init = parent / "__init__.py"
            if init.is_file():
                paths.add(init)
            parent = parent.parent
    return sorted(paths)


def _catalog(profile: dict) -> bytes:
    methods = sorted(profile["methods"])
    scenarios = sorted(profile["scenarios"])
    unsupported = {
        "PI_GRU": "requires the pinned local numeric PI-GRU artifact, diagnostic only",
        "G4_E18_Chamorro_Event": "requires the exact locally supplied archived Case 7 CSV; observational only, no independent reference",
    }
    availability = {}
    for scenario in scenarios:
        case = profile["scenarios"][scenario]
        cells = {}
        for method in methods:
            if scenario == "G4_E18_Chamorro_Event":
                status, reason = "unavailable", unsupported[scenario]
            elif method == "PI_GRU":
                status, reason = "unavailable", unsupported[method]
            elif case["reference_kind"] != "analytic":
                status, reason = "observed", "no independent reference"
            elif profile["methods"][method]["spec"].get("is_three_phase", False):
                status, reason = "unavailable", "incompatible channels"
            elif method == "Baseline_Passthrough":
                status, reason = "negative-control", None
            else:
                status, reason = "feasible", None
            cells[method] = status
            if reason:
                unsupported[f"{scenario}|{method}"] = reason
        availability[scenario] = cells
    data = {
        "schema": "registry-wasm-239-v1",
        "diagnostic": True,
        "policy": "catalog238 first-event phase-A segment; seeds 40124+zero-based block; no shift; independent and common-support RMSE",
        "methods": methods,
        "scenarios": scenarios,
        "availability": availability,
        "unsupported": unsupported,
    }
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def build(output: Path) -> Path:
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    if len(profile.get("methods", {})) != 40 or len(profile.get("scenarios", {})) != 28:
        raise ValueError("catalog238 registry counts drifted")
    entries: dict[str, bytes] = {
        "registry_runtime.py": (ROOT / "web/panel/registry_runtime.py").read_bytes(),
        "gru_web.py": (ROOT / "web/panel/gru_web.py").read_bytes(),
        "registry_catalog.json": (
            json.dumps(profile, sort_keys=True, separators=(",", ":")) + "\n"
        ).encode(),
        "_registry_catalog.py": ("PROFILE = " + repr(profile) + "\n").encode(),
        "catalog.json": _catalog(profile),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
    }
    for path in _source_closure():
        relative = path.relative_to(SRC).as_posix()
        entries[relative] = path.read_bytes()
        parent = path.parent
        while parent != SRC:
            package = parent / "__init__.py"
            name = package.relative_to(SRC).as_posix()
            if name not in entries:
                entries[name] = (
                    package.read_bytes()
                    if package.is_file()
                    else b'"""Packaged source namespace."""\n'
                )
            parent = parent.parent
    entries["openfreqbench/_version.py"] = (
        SRC / "openfreqbench/_version.py"
    ).read_bytes()
    for name in entries:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ValueError(f"unsafe zip path: {name}")
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, payload in sorted(entries.items()):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    path = build(args.output)
    print(f"Wrote {path} ({hashlib.sha256(path.read_bytes()).hexdigest()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
