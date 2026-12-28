"""Package static, immutable Studio assets. The compiler runs on the client."""

from hashlib import sha256
import json
from pathlib import Path
import runpy

from scripts.build_studies import ROOT, asset

STUDIO = ROOT / "lab/studio"
PYTHON_SHA = "e5dc5a398b07b54ea8fdb503bf68fb583d533f10ec3f930963e02b9505f7a763"


def interpreter(raw: bytes) -> bytes:
    """Limit the pinned CPython guest to 4096 pages, leaving its 160-page minimum."""
    if sha256(raw).hexdigest() != PYTHON_SHA:
        raise ValueError("Unexpected Python WASI package")
    # wasm section 5, one unbounded memory. Fail closed on any upstream change.
    old = b"\x05\x04\x01\x00\xa0\x01"
    start = 14123
    if raw[start : start + len(old)] != old:
        raise ValueError("Unexpected Python memory declaration")
    return raw[:start] + b"\x05\x06\x01\x01\xa0\x01\x80\x20" + raw[start + len(old) :]


def draws() -> bytes:
    """Freeze the actual NumPy phase and excitation stream. No reference or waveform."""
    import numpy as np

    generator = runpy.run_path(
        str(ROOT / "src/openfreqbench/application/panel_signals.py"),
    )
    data = np.empty((60, 8002), dtype="<f8")
    for block in range(60):
        phase, noise = generator["_draws"](generator["SEED"], block, "white")
        data[block, 0] = phase
        data[block, 1:] = noise
    if not np.isfinite(data).all():
        raise ValueError("Nonfinite panel draw")
    return data.tobytes()


def prepare(dest: Path, rust_example: bytes) -> dict:
    """Build lazy browser-only assets and derive one identity for the whole runtime."""
    packages = STUDIO / "node_modules"
    shim = packages / "@bjorn3/browser_wasi_shim"
    python = packages / "@antonz/python-wasi"
    assets = []

    def package(name, data):
        file = asset(dest, name, data)
        assets.append(file)
        return dict(file=file, sha256=sha256(data).hexdigest())

    example = package("rust-example.wasm", rust_example)
    example["source_sha256"] = sha256(
        (STUDIO / "method.rs").read_text(encoding="utf8").encode(),
    ).hexdigest()
    guest = package(
        "cpython.wasm",
        interpreter((python / "dist/python.wasm").read_bytes()),
    )
    table = package("draws.bin", draws())
    modules = {p.name: p.read_bytes() for p in sorted((shim / "dist").glob("*.js"))}
    key = sha256(
        b"".join(name.encode() + sha256(raw).digest() for name, raw in modules.items()),
    ).hexdigest()
    directory = dest / ("wasi-" + key[:16])
    directory.mkdir()
    for name, data in modules.items():
        (directory / name).write_bytes(data)
        assets.append(f"{directory.name}/{name}")
    source = (STUDIO / "python-job.js").read_text(encoding="utf8")
    source = source.replace("WASI_SHIM", directory.name + "/index.js")
    source = source.replace(
        "STUDIO_GUEST",
        json.dumps((ROOT / "scripts/studio_guest.py").read_text(encoding="utf8")),
    )
    job = package("python-job.js", source.encode())
    clang = packages / "@yowasp/clang/gen"
    bundle = (clang / "bundle.js").read_text(encoding="utf8")
    # Do not distribute a sysroot. Freestanding methods use no headers or host libraries.
    marker = next(line for line in bundle.splitlines() if '"usr": await fetch3' in line)
    if "llvm-resources.tar" not in marker:
        raise ValueError("Unrecognized compiler layout")
    bundle = bundle.replace(marker, '  "usr": {}')
    modules = {}
    for binary in sorted(clang.glob("llvm.*.wasm")):
        entry = package(binary.name, binary.read_bytes())
        bundle = bundle.replace("./" + binary.name, "./" + entry["file"])
        modules[entry["file"]] = entry["sha256"]
    if len(modules) != 4:
        raise ValueError("Unrecognized compiler modules")
    compiler = package("clang.js", bundle.encode())
    driver = (STUDIO / "clang-job.js").read_text(encoding="utf8")
    driver = driver.replace("CLANG_BUNDLE", compiler["file"]).replace(
        "CLANG_ASSETS",
        json.dumps(modules),
    )
    clang_job = package("clang-job.js", driver.encode())
    licenses = "Modified CPython WASI binary. Maximum memory set to 256 MiB. No source changes.\n"
    licenses += "YoWASP clang 22.0.0-git20695-13. Bundled loader modified to use hashed URLs and no sysroot. The included upstream README and repository specify Apache-2.0. The npm metadata says ISC. LLVM uses Apache-2.0 with LLVM exceptions. See upstream notices below.\n"
    for path in (
        python / "LICENSE",
        STUDIO / "CPYTHON-LICENSE.txt",
        shim / "LICENSE-MIT",
        STUDIO / "YOWASP-LICENSE.txt",
        STUDIO / "LLVM-LICENSE.txt",
    ):
        licenses += "\n" + path.read_text(encoding="utf8")
    package("wasm-licenses.txt", licenses.encode())
    runtime = sha256(
        json.dumps(
            [
                guest,
                table,
                key,
                job,
                clang_job,
                example,
                sha256((dest / "studio.wasm").read_bytes()).hexdigest(),
            ],
            sort_keys=True,
        ).encode(),
    ).hexdigest()
    return dict(
        example=example,
        python=guest,
        draws=table,
        job=job["file"],
        compiler=clang_job["file"],
        runtime=runtime,
        assets=assets,
    )
