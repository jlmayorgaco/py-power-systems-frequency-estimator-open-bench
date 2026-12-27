"""Strict scalar, AVX2 and isolated Wasm projections on fixed P03 inputs."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
import json
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
import time

import numpy as np
from scripts.build_lab import IMAGE, ROOT
from scripts.gpu_subspace244 import inputs

from openfreqbench.application.panel_protocol import file_sha

FLAGS = [
    "-std=c++17",
    "-O3",
    "-ffp-contract=off",
    "-fno-fast-math",
    "-fno-vectorize",
    "-fno-slp-vectorize",
]
BATCHES = (1, 16, 128)


def avx2_supported():
    """Fail closed on NumPy installations without a CPU dispatch table."""
    try:
        from numpy._core._multiarray_umath import __cpu_features__
    except ImportError:
        try:
            from numpy.core._multiarray_umath import __cpu_features__
        except ImportError:
            return False
    return bool(__cpu_features__.get("AVX2", False))


def build(folder, compiler, wasm):
    src = ROOT / "native" / "projection244.cpp"
    suffix = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    native = {}
    costs = {}
    for kind, flags in (("scalar", []), ("avx2", ["-mavx2", "-DOFB_AVX2"])):
        if kind == "avx2" and not avx2_supported():
            continue
        path = folder / (kind + suffix)
        start = time.perf_counter()
        subprocess.run(
            [compiler, "c++", *FLAGS, *flags, "-shared", str(src), "-o", str(path)],
            check=True,
        )
        costs[kind] = time.perf_counter() - start
        fn = ct.CDLL(str(path)).project244
        fn.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_uint, ct.c_uint]
        fn.restype = ct.c_int
        native[kind] = fn
    if wasm:
        for kind, flags in (
            ("portable", []),
            ("simd", ["-msimd128"]),
            (
                "threaded",
                [
                    "-msimd128",
                    "-pthread",
                    "-DOFB_THREADS",
                    "-sPTHREAD_POOL_SIZE=4",
                    "-sALLOW_BLOCKING_ON_MAIN_THREAD=1",
                ],
            ),
        ):
            start = time.perf_counter()
            subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "-v",
                    f"{src.parent}:/src:ro",
                    "-v",
                    f"{folder}:/out",
                    IMAGE,
                    "em++",
                    "/src/projection244.cpp",
                    *FLAGS,
                    *flags,
                    "-sMODULARIZE=1",
                    "-sEXPORT_NAME=createProjection",
                    "-sENVIRONMENT=web,worker",
                    '-sEXPORTED_RUNTIME_METHODS=["HEAPF64"]',
                    '-sEXPORTED_FUNCTIONS=["_malloc","_free","_project244"]',
                    "-o",
                    f"/out/{kind}.js",
                ],
                check=True,
                timeout=180,
            )
            costs[kind] = time.perf_counter() - start
    return native, costs


def batch(count):
    voltage, q = inputs(count)
    matrix = np.lib.stride_tricks.sliding_window_view(voltage, 85, axis=1)
    x = matrix.swapaxes(1, 2) @ q
    y = matrix @ x
    return (
        np.hstack((voltage, q.reshape(count, -1))),
        np.hstack((x.reshape(count, -1), y.reshape(count, -1))),
    )


def dispatch(fn, pool, src, dst, workers):
    def part(k):
        first = len(src) * k // workers
        last = len(src) * (k + 1) // workers
        if fn(src[first:].ctypes.data, dst[first:].ctypes.data, last - first, 1):
            raise ValueError("Failed projection")

    if workers == 1:
        part(0)
    else:
        list(pool.map(part, range(workers)))


def verify(actual, expected, strict):
    if not np.isfinite(actual).all():
        raise ValueError("Nonfinite projection output")
    if strict:
        np.testing.assert_array_equal(actual, expected)
    else:
        np.testing.assert_allclose(actual, expected, rtol=2e-13, atol=2e-13)


def measure(folder, native):
    rows = []
    for n in BATCHES:
        src, expected = batch(n)
        reference = np.empty_like(expected)
        with ThreadPoolExecutor(max_workers=4) as pool:
            dispatch(native["scalar"], pool, src, reference, 1)
            verify(reference, expected, False)
            with (folder / f"data-{n}.bin").open("xb") as stream:
                for a in (src, reference):
                    a.astype("<f8", copy=False).tofile(stream)
            target = np.empty_like(expected)
            configs = [(kind, w) for kind in native for w in (1, 2, 4) if w <= n]
            for trial in range(9):
                for kind, w in configs if trial % 2 == 0 else reversed(configs):
                    target.fill(np.nan)
                    start = time.perf_counter_ns()
                    dispatch(native[kind], pool, src, target, w)
                    ms = (time.perf_counter_ns() - start) / 1e6
                    verify(target, reference, True)
                    rows.append(
                        dict(
                            batch=n,
                            backend=kind,
                            workers=w,
                            trial=trial,
                            ms=ms,
                            max_abs=0.0,
                        ),
                    )
    return rows


def summarize(rows):
    keys = sorted({(r["batch"], r["backend"], r["workers"]) for r in rows})
    result = []
    for n, k, w in keys:
        trials = [
            r for r in rows if (r["batch"], r["backend"], r["workers"]) == (n, k, w)
        ]
        ms = [r["ms"] for r in trials]
        if (
            [r["trial"] for r in trials] != list(range(9))
            or not np.isfinite(ms).all()
            or min(ms) < 0
            or any(r["max_abs"] != 0 for r in trials)
        ):
            raise ValueError("Missing or invalid projection timing")
        result.append(
            dict(
                batch=n,
                backend=k,
                workers=w,
                first_ms=ms[0],
                median_ms=median(ms[1:]),
                max_abs=0.0,
            ),
        )
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--compiler", type=Path, required=True, help="Path to Zig")
    p.add_argument("--power", required=True)
    p.add_argument("--skip-wasm", action="store_true")
    a = p.parse_args()
    folder = a.output.resolve()
    folder.mkdir(exist_ok=False, parents=True)
    policy = dict(
        geometry="F34-00, H[83,85], endpoints 3169 + 10i, X=H.T Q, Y=H X",
        runtime=platform.platform(),
        python=platform.python_version(),
        numpy=np.__version__,
        compiler=subprocess.check_output([a.compiler, "version"], text=True).strip(),
        flags=FLAGS,
        image=IMAGE,
        avx2=avx2_supported(),
        precision="f64",
        power=a.power,
        batches=BATCHES,
        threads=[1, 2, 4],
        source=file_sha(ROOT / "native/projection244.cpp"),
    )
    (folder / "policy.json").write_text(json.dumps(policy, indent=2), encoding="utf8")
    native, build_s = build(folder, a.compiler, not a.skip_wasm)
    rows = measure(folder, native)
    report = dict(
        policy=policy,
        build_s=build_s,
        inputs={p.name: file_sha(p) for p in folder.glob("*.bin")},
    )
    if not a.skip_wasm:
        subprocess.run(
            ["node", str(ROOT / "scripts" / "projection244.cjs"), str(folder)],
            check=True,
            timeout=180,
        )
        browser = json.loads((folder / "browser.json").read_bytes())
        if not browser["isolated"] or len(browser["rows"]) != 117:
            raise ValueError("Expected complete isolated browser run")
        rows.extend(browser.pop("rows"))
        report["browser"] = browser
    report.update(summary=summarize(rows), rows=rows)
    (folder / "projection.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
