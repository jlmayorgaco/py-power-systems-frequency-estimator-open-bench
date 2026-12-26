"""Strict, independent Wasm artifact for the two P03 block kernels."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess

from scripts.build_lab import IMAGE, ROOT


def compile_wasm(destination: Path, docker: bool, *, simd: bool = True) -> Path:
    """Keep the versioned Q1 stream and candidate ABIs unchanged."""
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    name = "panel233.wasm" if simd else "panel233-portable.wasm"
    target = destination / name
    native = ROOT / "native"
    cmd = [
        "em++",
        "panel233.cpp",
        "-O3",
        "-std=c++17",
        "-ffp-contract=off",
        "-fno-fast-math",
        "-fno-exceptions",
        "-fno-rtti",
        "--no-entry",
        "-sSTANDALONE_WASM",
        "-sFILESYSTEM=0",
        "-sSTACK_SIZE=196608",
        "-sINITIAL_MEMORY=1048576",
        "-sALLOW_MEMORY_GROWTH=0",
        "-Wl,--export=__heap_base",
        "-sEXPORTED_FUNCTIONS=_ofb_panel233_version,_ofb_panel233_run",
        *(["-msimd128"] if simd else []),
        "-o",
        f"/out/{name}" if docker else str(target),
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
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true")
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    for flag in (True, False):
        print(compile_wasm(args.output, args.docker, simd=flag))
