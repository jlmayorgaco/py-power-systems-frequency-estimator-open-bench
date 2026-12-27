"""Build the same isolated FP64 subspace core for native and browser use."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

from scripts.build_lab import IMAGE, ROOT

FLAGS = [
    "-O3",
    "-std=c++17",
    "-ffp-contract=off",
    "-fno-fast-math",
    "-fno-exceptions",
    "-fno-rtti",
]


def compile_native(destination: Path, compiler: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    path = destination.resolve() / (
        "solver" + {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    )
    subprocess.run(
        [
            str(compiler),
            *(["c++"] if compiler.stem == "zig" else []),
            *([] if sys.platform == "win32" else ["-fPIC"]),
            *FLAGS,
            "-shared",
            str(ROOT / "native/subspace337.cpp"),
            "-o",
            str(path),
        ],
        check=True,
    )
    return path


def compile_wasm(destination: Path, docker: bool) -> Path:
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    name = "subspace338.wasm"
    native = ROOT / "native"
    cmd = [
        "em++",
        "subspace337.cpp",
        *FLAGS,
        "-msimd128",
        "--no-entry",
        "-sSTANDALONE_WASM",
        "-sFILESYSTEM=0",
        "-sSTACK_SIZE=524288",
        "-sINITIAL_MEMORY=1048576",
        "-sALLOW_MEMORY_GROWTH=0",
        "-Wl,--export=__heap_base",
        "-sEXPORTED_FUNCTIONS=_ofb_subspace_version,_ofb_subspace_run",
        "-o",
        f"/out/{name}" if docker else str(destination / name),
    ]
    if docker:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{native}:/src:ro",
            "-v",
            f"{destination}:/out",
            "-w",
            "/src",
            IMAGE,
            *cmd,
        ]
    subprocess.run(cmd, check=True, cwd=native)
    return destination / name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, help="Path to Zig, g++ or clang++")
    parser.add_argument("--docker", action="store_true")
    parser.add_argument("--native-only", action="store_true")
    args = parser.parse_args()
    if args.compiler:
        print(compile_native(args.output, args.compiler))
    if not args.native_only:
        print(compile_wasm(args.output, args.docker))
    elif not args.compiler:
        parser.error("--native-only requires --compiler")
