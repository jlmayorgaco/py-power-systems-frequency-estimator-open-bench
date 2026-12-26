"""Build the optional CPU library in build/native. Invoke with a trusted C++ compiler."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compiler",
        default=os.getenv("CXX", "c++"),
        help="g++, clang++, cl or zig",
    )
    parser.add_argument(
        "--panel233",
        action="store_true",
        help="build the standalone frozen P03 IPDFT/TFT batch library",
    )
    args = parser.parse_args()
    compiler = shutil.which(args.compiler)
    if not compiler:
        parser.error(f"C++ compiler not found: {args.compiler}")
    compiler = Path(compiler).resolve()
    dst = ROOT / "build" / "native"
    dst.mkdir(parents=True, exist_ok=True)
    ext = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    stem = "panel233" if args.panel233 else "ofb_kernels"
    library = dst / (stem + ext)
    source = ROOT / "native" / ("panel233.cpp" if args.panel233 else "ofb_kernels.cpp")
    if compiler.stem.lower() == "cl":
        cmd = [
            str(compiler),
            "/std:c++17",
            "/O2",
            "/fp:strict",
            "/LD",
            str(source),
            "/Fe:" + str(library),
        ]
    else:
        cmd = [str(compiler)]
        if compiler.stem.lower() == "zig":
            # No C++ runtime is needed for these allocation-free kernels.
            cmd += ["c++"] if args.panel233 else ["cc", "-x", "c++"]
        cmd += [
            "-std=c++17",
            "-O3",
            "-fno-fast-math",
            "-ffp-contract=off",
            "-fno-exceptions",
            "-fno-rtti",
            "-shared",
        ]
        if sys.platform != "win32":
            cmd += ["-fPIC"]
        cmd += [str(source), "-o", str(library)]
    started = perf_counter()
    subprocess.run(cmd, cwd=dst, check=True)
    print(f"{library} ({perf_counter() - started:.3f} s)")


if __name__ == "__main__":
    main()
