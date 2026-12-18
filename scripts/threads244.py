"""Build and run isolated Chromium tests for threaded SIMD scoring."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import time

if __package__:
    from .accel244 import fixtures
else:
    from accel244 import fixtures


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--web", type=Path, default=Path("artifacts/program/web"))
    p.add_argument("--compiler-image", default="emscripten/emsdk:4.0.20")
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for count in (1, 8, 32, 128):
        y, truth, valid, age = fixtures(count)
        with (args.output / f"data-{count}.bin").open("wb") as f:
            f.write(y.astype("<f8").tobytes())
            f.write(truth.astype("<f8").tobytes())
            f.write(valid.astype("u1").tobytes())
            f.write(age.astype("u1").tobytes())
    start = time.perf_counter()
    root = Path.cwd().resolve()
    relative = args.output.resolve().relative_to(root).as_posix()
    command = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{root}:/work",
        "-w",
        "/work",
        args.compiler_image,
        "em++",
        "native/threads244.cpp",
        "-O3",
        "-pthread",
        "-msimd128",
        "-ffp-contract=off",
        "-sMODULARIZE=1",
        "-sEXPORT_NAME=createThreads244",
        "-sPTHREAD_POOL_SIZE=4",
        "-sALLOW_BLOCKING_ON_MAIN_THREAD=1",
        '-sEXPORTED_RUNTIME_METHODS=["HEAPF64"]',
        "-sINITIAL_MEMORY=67108864",
        "-sENVIRONMENT=web,worker",
        '-sEXPORTED_FUNCTIONS=["_terms_batch","_malloc","_free"]',
        "-o",
        f"{relative}/thread.js",
    ]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=180)
    (args.output / "build.log").write_text(proc.stdout + proc.stderr, encoding="utf8")
    proc.check_returncode()
    (args.output / "build-seconds.txt").write_text(
        str(time.perf_counter() - start),
        encoding="ascii",
    )
    subprocess.run(
        [
            "node",
            "scripts/threads244.cjs",
            str(args.output.resolve()),
            str(args.web.resolve()),
        ],
        check=True,
        timeout=240,
    )
    data = json.loads((args.output / "browser.json").read_text(encoding="utf8"))
    summary = []
    for count in (1, 8, 32, 128):
        for kind, workers in (
            ("portable", 1),
            ("simd", 1),
            ("threaded", 1),
            ("threaded", 2),
            ("threaded", 4),
        ):
            values = [
                r["ms"]
                for r in data["rows"]
                if (r["count"], r["kind"], r["workers"]) == (count, kind, workers)
            ]
            summary.append(
                dict(
                    streams=count,
                    backend=kind,
                    workers=workers,
                    median_ms=statistics.median(values),
                    min_ms=min(values),
                    max_ms=max(values),
                ),
            )
    (args.output / "summary.json").write_text(
        json.dumps(
            dict(
                summary=summary,
                cold_ms=data["cold"],
                isolated=data["isolated"],
                unsupported_rejected=data["unsupportedRejected"],
                compiler_image=args.compiler_image,
                sha256={
                    name: hashlib.sha256((args.output / name).read_bytes()).hexdigest()
                    for name in ("thread.js", "thread.wasm")
                },
                user_agent=data["userAgent"],
                logical_cpus=data["logicalCpus"],
            ),
            indent=2,
        ),
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
