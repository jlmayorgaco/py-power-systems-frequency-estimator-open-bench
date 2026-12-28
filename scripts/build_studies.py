"""Assemble the two research workers from pinned static dependencies."""

from __future__ import annotations

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "web/panel"
SOURCE = ROOT / "src/openfreqbench"
P03_SHA = "36b4c285c2f6325dfe3294e95c65aa6f0d494bf7619f233eed990ca824454e6f"
PYODIDE = "0.29.3"
NUMPY_SHA = "6eaab6a7bb658d71ebe702911a3deab715323642462eb41b65565ca6a7cc23f1"


def panel_zip(target: Path) -> None:
    """Combine the licensed, source-only upstream snapshot with the live scorer."""
    vendor = PANEL / "p03-source.zip"
    if sha256(vendor.read_bytes()).hexdigest() != P03_SHA:
        raise ValueError("Unexpected P03 sources")
    with ZipFile(vendor) as sources:
        files = {name: sources.read(name) for name in sources.namelist()}
    for name, path in {
        "panel_signals.py": SOURCE / "application/panel_signals.py",
        "panel_metrics.py": SOURCE / "metrics/panel.py",
        "runtime.py": PANEL / "runtime.py",
        "hot233.py": PANEL / "hot233.py",
        "coefficients233.py": PANEL / "coefficients233.py",
    }.items():
        files[name] = path.read_text(encoding="utf8").encode()
    with ZipFile(target, "w") as output:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            output.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def install_python(dest: Path, deps: Path) -> list[str]:
    """Keep the interpreter on this origin. Download the wheel only at build time."""
    if json.loads((deps / "package.json").read_bytes())["version"] != PYODIDE:
        raise ValueError("Unexpected interpreter version")
    names = [
        "pyodide.js",
        "pyodide.asm.js",
        "pyodide.asm.wasm",
        "python_stdlib.zip",
        "pyodide-lock.json",
    ]
    target = dest / ("pyodide-" + PYODIDE)
    target.mkdir(exist_ok=True, parents=True)
    for name in names:
        (target / name).write_bytes((deps / name).read_bytes())
    wheel = json.loads((target / names[-1]).read_bytes())["packages"]["numpy"]
    name = "numpy-2.2.5-cp313-cp313-pyodide_2025_0_wasm32.whl"
    if wheel["file_name"] != name or wheel["sha256"] != NUMPY_SHA:
        raise ValueError("Unexpected NumPy lock")
    path = deps / name
    if path.exists():
        data = path.read_bytes()
    else:
        with urlopen(
            f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{name}",
            timeout=90,
        ) as response:
            data = response.read(20_000_000)
    if sha256(data).hexdigest() != NUMPY_SHA:
        raise ValueError("Unexpected NumPy bytes")
    (target / name).write_bytes(data)
    return [f"{target.name}/{file}" for file in [*names, name]]


def asset(dest: Path, name: str, data: bytes) -> str:
    file = Path(name)
    result = f"{file.stem}.{sha256(data).hexdigest()[:16]}{file.suffix}"
    (dest / result).write_bytes(data)
    return result


def package(
    dest: Path,
    dependencies: Path,
    *,
    studio: str | dict | None = None,
) -> tuple[list[str], list[str], dict[str, str]]:
    from scripts.pack_registry import build

    lazy = install_python(dest, dependencies)
    panel_zip(dest / "panel.zip")
    build(dest / "registry.zip")
    with ZipFile(dest / "registry.zip") as archive:
        catalog = json.loads(archive.read("catalog.json"))
        catalog.pop("availability", None)
        catalog["unsupported"] = {
            key: value
            for key, value in catalog["unsupported"].items()
            if "|" not in key
        }
    modules = {}
    for name in ("panel", "registry"):
        path = dest / f"{name}.zip"
        data = path.read_bytes()
        path.unlink()
        file = asset(dest, path.name, data)
        modules[name] = {"file": file, "sha256": sha256(data).hexdigest()}
        lazy.append(file)

    def kernel(filename: str) -> dict[str, str] | None:
        compiled = dest / filename
        if not compiled.is_file():
            return None
        raw = compiled.read_bytes()
        name = asset(dest, compiled.name, raw)
        lazy.append(name)
        compiled.unlink()
        return {"file": name, "sha256": sha256(raw).hexdigest()}

    accelerator = kernel("panel233.wasm")
    subspace = kernel("subspace338.wasm")
    if subspace and not accelerator:
        raise ValueError("The subspace module requires the panel filters")
    worker = (PANEL / "research-worker.js").read_text(encoding="utf8")
    worker = worker.replace("PANEL_ACCELERATOR", json.dumps(accelerator)).replace(
        "/* BLOCK_WRAPPER */",
        (PANEL / "wasm233.js").read_text(encoding="utf8"),
    )
    worker = worker.replace("SUBSPACE_ACCELERATOR", json.dumps(subspace)).replace(
        "/* SUBSPACE_WRAPPER */",
        (PANEL / "wasm338.js").read_text(encoding="utf8") if subspace else "",
    )
    worker = worker.replace("RESEARCH_MODULES", json.dumps(modules)).replace(
        "PYODIDE_VERSION",
        PYODIDE,
    )
    candidate_source = (
        (ROOT / "web/lab/candidate.js").read_text(encoding="utf8").encode()
    )
    library = asset(dest, "candidate.js", candidate_source)
    task = (
        (PANEL / "candidate-job.js")
        .read_text(encoding="utf8")
        .replace("CANDIDATE_LIBRARY", library)
    )
    job = asset(dest, "candidate-job.js", task.encode())
    jobs = [job]
    browser = studio if isinstance(studio, dict) else None
    studio_info = None
    bridge = ""
    if studio:
        local = ROOT / "lab/studio"
        compiled = kernel("studio.wasm")
        if not compiled:
            raise ValueError("Missing local studio module")
        screen = (SOURCE / "metrics/iec_2018.py").read_bytes()
        edition = next(
            ast.literal_eval(node.value)
            for node in ast.parse(screen).body
            if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "EDITION"
        )
        studio_info = dict(
            **compiled,
            runtime=browser["runtime"] if browser else studio,
            browser=browser,
            screen_edition=edition,
            screen_sha256=sha256(screen).hexdigest(),
        )
        editor = local / "node_modules/codemirror"
        license_text = (editor / "LICENSE").read_text(encoding="utf8")
        bridge = f"/* {license_text} */\n" + ";\n".join(
            path.read_text(encoding="utf8")
            for path in [
                editor / "lib/codemirror.js",
                editor / "addon/mode/simple.js",
                editor / "addon/edit/matchbrackets.js",
                editor / "mode/rust/rust.js",
                editor / "mode/python/python.js",
                editor / "mode/clike/clike.js",
                local / "bridge.js",
            ]
        )
        if browser:
            # The first Studio visit can race service worker installation.
            lazy.remove(compiled["file"])
            jobs.append(compiled["file"])
            lazy.extend(browser["assets"])
            worker = (
                (local / "simulation.js")
                .read_text(encoding="utf8")
                .replace("SIMULATION_BUILD", json.dumps(studio_info))
                + "\n"
                + worker
            )
            start = bridge.index("async function workstationSource")
            stop = bridge.index("async function checkBrowserSource", start)
            bridge = bridge[:start] + bridge[stop:]
        task = (
            (local / "job.js")
            .read_text(encoding="utf8")
            .replace("CANDIDATE_LIBRARY", library)
            .replace("STUDIO_INFO", json.dumps(studio_info))
        )
        if not browser:
            jobs.append(asset(dest, "local-job.js", task.encode()))
    worker = worker.replace("CANDIDATE_JOB", job).replace(
        "LOCAL_JOB",
        json.dumps(jobs[1] if studio and not browser else None),
    )
    script = asset(dest, "research-worker.js", worker.encode())
    settings = dict(
        studio=studio_info,
        worker=script,
        catalog=catalog,
        engines=modules,
        accelerator=accelerator,
        subspace=subspace,
        pyodide=PYODIDE,
        bytes=sum(
            (dest / name).stat().st_size
            for name in lazy
            if not browser or name not in browser["assets"]
        ),
    )
    js = (
        (PANEL / "studies.js")
        .read_text(encoding="utf8")
        .replace("STUDY_BUILD", json.dumps(settings))
    )
    app = asset(dest, "studies.js", (js + "\n" + bridge).encode())
    return (
        [script, app, *jobs],
        lazy,
        {name + "-web-v1": row["sha256"] for name, row in modules.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--dependencies",
        type=Path,
        default=PANEL / "node_modules/pyodide",
    )
    args = parser.parse_args()
    print(package(args.output, args.dependencies))
