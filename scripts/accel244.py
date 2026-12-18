"""Benchmark matched f64 independent scoring terms and ordered reductions."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import time

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np  # noqa: E402
import psutil  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

SOURCE = r"""
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif
typedef double pair __attribute__((vector_size(16)));
API int scalar_terms(const double *y, const double *t, double *o, unsigned n) {
    for (unsigned i=0; i<n; ++i) { double d=y[i]-t[i]; o[i]=d*d; }
    return 0;
}
API int vector_terms(const double *y, const double *t, double *o, unsigned n) {
    unsigned i=0;
    for (; i+1<n; i+=2) {
        pair a,b;
        __builtin_memcpy(&a,y+i,16); __builtin_memcpy(&b,t+i,16);
        pair d=a-b; pair q=d*d; __builtin_memcpy(o+i,&q,16);
    }
    for (; i<n; ++i) { double d=y[i]-t[i]; o[i]=d*d; }
    return 0;
}
"""


def fixtures(count, samples=8001):
    rng = np.random.default_rng(244)
    truth = np.ascontiguousarray(60 + rng.normal(0, 0.02, (count, samples)))
    y = np.ascontiguousarray(truth + rng.normal(0, 0.1, (count, samples)))
    age = np.broadcast_to(np.arange(samples) % 101, y.shape).copy()
    valid = (np.arange(samples)[None, :] >= 40) & (age < 85)
    y[~valid] = np.nan
    return y, truth, valid, age


def compile_kernel(compiler, folder):
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / "terms.cpp"
    source.write_text(SOURCE, encoding="ascii")
    dll = folder / ("terms.dll" if os.name == "nt" else "terms.so")
    command = [
        str(compiler.resolve()),
        "c++",
        "-x",
        "c++",
        "-O3",
        "-shared",
        "-fno-vectorize",
        "-fno-slp-vectorize",
        "-ffp-contract=off",
        str(source.resolve()),
        "-o",
        str(dll.resolve()),
    ]
    start = time.perf_counter()
    proc = subprocess.run(command, capture_output=True, text=True, timeout=120)
    elapsed = time.perf_counter() - start
    (folder / "compile.log").write_text(proc.stdout + proc.stderr, encoding="utf8")
    if proc.returncode:
        raise RuntimeError("Native compilation failed; inspect compile.log")
    return dll, elapsed, command


def bind(dll, name):
    lib = ct.CDLL(str(dll.resolve()))
    fn = getattr(lib, name)
    ptr = ct.POINTER(ct.c_double)
    fn.argtypes = [ptr, ptr, ptr, ct.c_uint]
    fn.restype = ct.c_int

    def call(y, truth, out):
        if fn(
            y.ctypes.data_as(ptr),
            truth.ctypes.data_as(ptr),
            out.ctypes.data_as(ptr),
            len(y),
        ):
            raise RuntimeError("Native scoring failure")

    return call


def run_batch(data, kernel, workers):
    y, truth, valid, age = data

    def one(i):
        terms = np.empty(y.shape[1], dtype=np.float64)
        kernel(y[i], truth[i], terms)
        mask = valid[i] & np.isfinite(terms)
        # Ordered summation and age checks are identical for every backend.
        if not mask.any():
            raise ValueError("No valid samples")
        total = np.add.accumulate(terms[mask], dtype=np.float64)[-1]
        return (
            float(np.sqrt(total / mask.sum())),
            int(mask.sum()),
            int(age[i, mask].max()),
        )

    if workers == 1:
        return list(map(one, range(len(y))))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, range(len(y))))


def portable(y, truth, out):
    np.subtract(y, truth, out=out)
    np.square(out, out=out)


def benchmark(compiler, output, repetitions=5, production=None):
    output.mkdir(parents=True, exist_ok=False)
    dll, compile_seconds, command = compile_kernel(compiler, output / "native")
    scalar, vector = bind(dll, "scalar_terms"), bind(dll, "vector_terms")
    kernels = {"numpy": portable, "scalar": scalar, "simd128": vector}
    if production:
        kernels["production_abi"] = bind(production, "ofb_terms")
    rows = []
    parity_rows = []
    cold_rows = []
    with threadpool_limits(limits=1):
        for count in (1, 8, 32, 128):
            data = fixtures(count)
            reference = run_batch(data, portable, 1)
            cases = [(name, workers) for name in kernels for workers in (1, 2, 4)]
            y, truth, valid, age = data
            expected = (y - truth) ** 2
            for name, kernel in kernels.items():
                actual = np.empty_like(expected)
                for i in range(count):
                    kernel(y[i], truth[i], actual[i])
                np.testing.assert_array_equal(
                    np.isfinite(actual),
                    np.isfinite(expected),
                )
                error = np.abs(actual[valid] - expected[valid])
                np.testing.assert_array_equal(actual[valid], expected[valid])
                parity_rows.append(
                    dict(
                        streams=count,
                        backend=name,
                        max_abs=float(error.max()),
                        p99_abs=float(np.percentile(error, 99)),
                        missing=int((~valid).sum()),
                        max_age=int(age[valid].max()),
                    ),
                )
            for name, workers in cases:
                begin = time.perf_counter()
                result = run_batch(data, kernels[name], workers)
                cold_rows.append(
                    dict(
                        streams=count,
                        backend=name,
                        workers=workers,
                        first_batch_seconds=time.perf_counter() - begin,
                    ),
                )
                np.testing.assert_array_equal(result, reference)
            for rep in range(repetitions):
                order = cases[rep % len(cases) :] + cases[: rep % len(cases)]
                for name, workers in order:
                    begin = time.perf_counter()
                    run_batch(data, kernels[name], workers)
                    rows.append(
                        dict(
                            streams=count,
                            samples=8001,
                            backend=name,
                            workers=workers,
                            repetition=rep,
                            seconds=time.perf_counter() - begin,
                        ),
                    )
    with (output / "timings.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = []
    for count in (1, 8, 32, 128):
        for name in kernels:
            for workers in (1, 2, 4):
                values = [
                    r["seconds"]
                    for r in rows
                    if (r["streams"], r["backend"], r["workers"])
                    == (count, name, workers)
                ]
                summary.append(
                    dict(
                        streams=count,
                        backend=name,
                        workers=workers,
                        median=float(np.median(values)),
                        minimum=min(values),
                        maximum=max(values),
                    ),
                )
    card = dict(
        platform=platform.platform(),
        cpu=platform.processor(),
        logical_cpus=os.cpu_count(),
        numpy=np.__version__,
        python=platform.python_version(),
        power_mode="unrecorded",
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            text=True,
        ).strip(),
        compiler_version=subprocess.check_output(
            [str(compiler.resolve()), "version"],
            text=True,
        ).strip(),
        precision="f64",
        blas_threads=1,
        vector_bytes=16,
        compile_seconds=compile_seconds,
        command=command,
        source_sha256=hashlib.sha256(SOURCE.encode()).hexdigest(),
        peak_parent_working_set_bytes=getattr(
            psutil.Process().memory_info(),
            "peak_wset",
            psutil.Process().memory_info().rss,
        ),
        gpu="not tested",
        parity=parity_rows,
        first_batches_after_parity=cold_rows,
        summary=summary,
    )
    (output / "summary.json").write_text(json.dumps(card, indent=2), encoding="utf8")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(8, 5))
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    for name in kernels:
        for workers in (1, 2, 4):
            points = [
                r for r in summary if r["backend"] == name and r["workers"] == workers
            ]
            ax.plot(
                [r["streams"] for r in points],
                [1000 * r["median"] for r in points],
                marker="o",
                label=f"{name} / {workers}",
            )
    ax.set(
        xscale="log",
        yscale="log",
        xlabel="Independent streams",
        ylabel="Warm batch time (ms)",
    )
    ax.legend(fontsize=7, ncol=2)
    fig.savefig(output / "crossover.png")
    return card


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiler", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--production", type=Path)
    p.add_argument("--repetitions", type=int, default=5)
    args = p.parse_args()
    benchmark(args.compiler, args.output, args.repetitions, args.production)
