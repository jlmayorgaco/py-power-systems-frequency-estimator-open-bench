"""Build a private static laboratory from the same C++ source as the native adapter."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "emscripten/emsdk:4.0.20@sha256:460fff8f8ac87e11b16447fbd66538a686eafa0e4fb977aa0989ed19fe2079f7"
EXPORTS = [
    "_ofb_stream_version",
    "_ofb_stream_init",
    "_ofb_stream_push",
    "_ofb_terms",
    "_ofb_wire",
]


def build(dest, docker, dependencies=None, *, studio=None):
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "ofb-wire-v2", "build": "4.0.20", "modules": {}}
    src = ROOT / "native"
    for name, options in [("portable", []), ("simd", ["-msimd128"])]:
        target = dest / f"{name}.wasm"
        cmd = [
            "em++",
            "ofb_kernels.cpp",
            "-o",
            "/out/" + target.name if docker else str(target),
            "-std=c++17",
            "-O3",
            "-ffp-contract=off",
            "-fno-fast-math",
            "-fno-exceptions",
            "-fno-rtti",
            "--no-entry",
            "-sSTANDALONE_WASM",
            "-sFILESYSTEM=0",
            "-sINITIAL_MEMORY=4194304",
            "-sSTACK_SIZE=65536",
            "-sALLOW_MEMORY_GROWTH=0",
            "-sEXPORTED_FUNCTIONS=" + ",".join(EXPORTS),
            *options,
        ]
        if docker:
            cmd = [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                f"{src}:/src:ro",
                "-v",
                f"{dest}:/out",
                "-w",
                "/src",
                IMAGE,
                *cmd,
            ]
        subprocess.run(cmd, check=True, cwd=src)
        data = target.read_bytes()
        digest = sha256(data).hexdigest()
        asset = f"{name}.{digest[:16]}.wasm"
        target.replace(dest / asset)
        manifest["modules"][name] = dict(file=asset, sha256=digest, bytes=len(data))
    if dependencies is not None:
        from scripts import build233, build338

        build233.compile_wasm(dest, docker)
        build338.compile_wasm(dest, docker)
    frontend(dest, manifest, dependencies, studio=studio)


def frontend(dest, manifest, dependencies=None, *, studio=None):
    src = ROOT / "web" / "lab"
    local = ROOT / "web/panel/node_modules/.bin"
    compiler = shutil.which("tsc", path=str(local)) if studio else shutil.which("tsc")
    if compiler is None:
        raise RuntimeError("Add TypeScript 5.9.3 tsc to PATH")
    subprocess.run(
        [
            compiler,
            str(src / "app.ts"),
            "--strict",
            "--target",
            "es2022",
            "--outDir",
            str(dest),
        ],
        check=True,
    )
    app = (dest / "app.js").read_text(encoding="utf8")
    (dest / "app.js").unlink()
    files = [
        "./",
        "index.html",
        "manifest.json",
        *[item["file"] for item in manifest["modules"].values()],
    ]

    def asset(name, content):
        data = content.encode("utf8")
        file = f"{Path(name).stem}.{sha256(data).hexdigest()[:16]}{Path(name).suffix}"
        (dest / file).write_bytes(data)
        files.append(file)
        return file

    def source(name):
        return (src / name).read_text(encoding="utf8")

    candidate = asset("candidate.js", source("candidate.js"))
    worker = asset(
        "worker.js",
        source("worker.js").replace("CANDIDATE_FILE", candidate),
    )
    script = asset(
        "app.js",
        app.replace("WORKER_FILE", worker).replace(
            "ENGINE_SHA",
            manifest["modules"]["portable"]["sha256"],
        ),
    )
    template = asset(
        "tutorial.cpp",
        (ROOT / "native/tutorial242.cpp").read_text(encoding="utf8"),
    )
    styles = source("style.css")
    if studio:
        if isinstance(studio, dict):
            manifest["browser_runtime"] = studio
        manifest["studio_runtime"] = (
            studio["runtime"] if isinstance(studio, dict) else studio
        )
        manifest["studio_sha256"] = sha256(
            (dest / "studio.wasm").read_bytes(),
        ).hexdigest()
        studio_dir = ROOT / "lab/studio"
        editor = studio_dir / "node_modules/codemirror"
        styles += (editor / "lib/codemirror.css").read_text(encoding="utf8")
        styles += (studio_dir / "editor.css").read_text(encoding="utf8")
    html = (
        source("index.html")
        .replace("STYLE_FILE", asset("style.css", styles))
        .replace("APP_FILE", script)
        .replace("TEMPLATE_FILE", template)
    )
    lazy = []
    share = asset("share.js", source("share.js"))
    html = html.replace("<!-- SHARE_RESULTS -->", source("share.html")).replace(
        "<!-- REVIEW_SCRIPT -->",
        f'<script defer src="{share}"></script>',
    )
    if dependencies is not None:
        from scripts.build_studies import PANEL, package

        for key, name in (("panel", "panel233"), ("subspace", "subspace338")):
            module = dest / f"{name}.wasm"
            if module.is_file():
                digest = sha256(module.read_bytes()).hexdigest()
                manifest[f"{key}_kernel_sha256"] = digest
        more, lazy, manifest["studies"] = package(dest, dependencies, studio=studio)
        files.extend(more)
        links = (PANEL / "navigation.html").read_text(encoding="utf8")
        if isinstance(studio, dict):
            links = links.replace(
                "</div>",
                '<a href="studies.html#studio">Method studio</a></div>',
            )
        html = html.replace("<!-- RESEARCH_LINKS -->", links)
        page = html.split("<!-- QUICK_START -->")[0]
        page += (
            (PANEL / "studies.html")
            .read_text(encoding="utf8")
            .replace("TEMPLATE_FILE", template)
        )
        page += html.split("<!-- QUICK_END -->")[1]
        page = page.replace(script, more[1]).replace(
            "Frequency lab ·",
            "Paired studies ·",
        )
        page = page.replace("Exploratory protocol 241-v1", "Browser studies")
        manifest["studies_page_sha256"] = sha256(page.encode()).hexdigest()
        (dest / "studies.html").write_bytes(page.encode())
        files.append("studies.html")
    (dest / "index.html").write_bytes(html.encode())
    manifest["assets"] = files[5:]
    manifest["on_demand"] = lazy
    manifest["lazy_sha256"] = {
        name: sha256((dest / name).read_bytes()).hexdigest() for name in lazy
    }
    (dest / "manifest.json").write_bytes(
        (json.dumps(manifest, indent=2) + "\n").encode(),
    )
    key = sha256((html + json.dumps(manifest) + source("sw.js")).encode()).hexdigest()
    (dest / "sw.js").write_bytes(
        source("sw.js")
        .replace("LAB_FILES", json.dumps(files))
        .replace("LAZY_FILES", json.dumps(manifest["lazy_sha256"]))
        .replace("BUILD_KEY", key)
        .encode(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--docker", action="store_true")
    parser.add_argument("--studies", type=Path, metavar="PYODIDE_DIR")
    args = parser.parse_args()
    build(args.output, args.docker, args.studies)
