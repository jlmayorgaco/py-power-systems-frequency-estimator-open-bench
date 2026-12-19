"""Bounded worker scaling for the opt-in native TKEO stream."""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
import contextlib
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
import platform
import sys
import time

import numpy as np
import psutil
from threadpoolctl import threadpool_limits

from openfreqbench.adapters.stream import NativeStream
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)

FS = 10000
SAMPLES = 8192
CASES = 16
WORKERS = (1, 2, 4, 8)
ATOL = 1e-8
RTOL = 1e-10
MIB = 1024**2


def encode(x):
    return json.dumps(
        x,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def hash_bytes(x):
    return sha256(x).hexdigest()


def file_hash(p):
    return hash_bytes(Path(p).read_bytes())


def signal(case):
    rng = np.random.default_rng(233000 + case)
    t = np.arange(SAMPLES, dtype=float) / FS
    f = 58 + case * 0.25
    v = np.cos(
        2 * np.pi * (f * t + (case - 8) * t * t / 2) + rng.uniform(-np.pi, np.pi),
    )
    v[SAMPLES // 2 :] *= 0.75
    if case % 2:
        v += rng.normal(0, 0.001, SAMPLES)
    return v


def reference(v):
    hz, valid, codes = TKEOBackwardV1().process_block(v)
    return np.arange(len(v)) / FS, hz, valid, codes


def init_worker():
    global _limits
    _limits = threadpool_limits(limits=1)


def card(library):
    return dict(
        python=sys.version,
        platform=platform.platform(),
        machine=platform.machine(),
        processor=platform.processor(),
        logical_cpus=os.cpu_count(),
        numpy=np.__version__,
        library_sha256=file_hash(library),
        source_sha256=file_hash(__file__),
        reference_sha256=file_hash(sys.modules[TKEOBackwardV1.__module__].__file__),
        fs=FS,
        samples=SAMPLES,
        cases=CASES,
        atol=ATOL,
        rtol=RTOL,
        inner_threads=1,
        seed_base=233000,
        schema="stream233-v1",
    )


def compare(actual, expected):
    ta, ha, va, ca = actual
    te, he, ve, ce = expected
    if not np.array_equal(va, ve) or not np.array_equal(ca, ce):
        raise ValueError("Decision or validity mismatch")
    if not np.allclose(ta, te, atol=ATOL, rtol=RTOL) or not np.allclose(
        ha,
        he,
        atol=ATOL,
        rtol=RTOL,
    ):
        raise ValueError("Numeric parity mismatch")
    return dict(
        max_time_error=float(np.max(np.abs(ta - te))),
        max_hz_error=float(np.max(np.abs(ha - he))),
    )


def job(args):
    folder, library, backend, workers, case, identity = args
    folder = Path(folder)
    target = folder / f"{backend}-{workers}-{case:03}.json"
    if target.exists():
        saved = json.loads(target.read_text(encoding="utf-8"))
        payload = saved["payload"]
        if (
            saved["sha256"] != hash_bytes(encode(payload))
            or payload["identity"] != identity
            or payload.get("backend") != backend
            or payload.get("workers") != workers
            or payload.get("case") != case
        ):
            raise ValueError("Invalid resume record")
        return dict(payload, resumed=True)
    start = time.perf_counter()
    v = signal(case)
    with np.load(folder / f"reference-{case:03}.npz", allow_pickle=False) as data:
        expected = tuple(data[k] for k in ("time", "hz", "valid", "codes"))
    prepared = time.perf_counter()
    if backend == "python":
        actual = reference(v)
    else:
        actual = NativeStream(Path(library), "TKEOBackwardV1").push(v)
    computed = time.perf_counter()
    deviation = compare(actual, expected)
    checked = time.perf_counter()
    payload = dict(
        identity=identity,
        backend=backend,
        workers=workers,
        case=case,
        prepare_s=prepared - start,
        compute_s=computed - prepared,
        validate_s=checked - computed,
        pid=os.getpid(),
        rss_bytes=psutil.Process().memory_info().rss,
        **deviation,
    )
    data = dict(payload=payload, sha256=hash_bytes(encode(payload)))
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(encode(data))
    tmp.replace(target)
    return dict(payload, resumed=False)


def rss_tree():
    p = psutil.Process()
    total = p.memory_info().rss
    for child in p.children(recursive=True):
        with contextlib.suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            total += child.memory_info().rss
    return total


def run_group(folder, library, backend, workers, identity, ceiling):
    jobs = iter(
        (str(folder), str(library), backend, workers, i, identity) for i in range(CASES)
    )
    result = []
    start = time.perf_counter()
    peak = rss_tree()
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=init_worker,
    ) as pool:
        pending = set()
        for _ in range(workers):
            item = next(jobs, None)
            if item is not None:
                pending.add(pool.submit(job, item))
        while pending:
            done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            peak = max(peak, rss_tree())
            if peak > ceiling:
                for future in pending:
                    future.cancel()
                raise MemoryError("Observed process-tree memory exceeds ceiling")
            for future in done:
                result.append(future.result())
                item = next(jobs, None)
                if item is not None:
                    pending.add(pool.submit(job, item))
    wall = time.perf_counter() - start
    result.sort(key=lambda r: r["case"])
    resumed = sum(r["resumed"] for r in result)
    return dict(
        backend=backend,
        workers=workers,
        wall_s=wall,
        peak_tree_rss_bytes=peak,
        resumed=resumed,
        comparable=resumed == 0,
        stage_sum_s={
            k: sum(r[k] for r in result)
            for k in ("prepare_s", "compute_s", "validate_s")
        },
        max_hz_error=max(r["max_hz_error"] for r in result),
        max_time_error=max(r["max_time_error"] for r in result),
        cases=result,
    )


def prepare_reference(path, case):
    t, hz, valid, codes = reference(signal(case))
    expected = dict(time=t, hz=hz, valid=valid, codes=codes)
    if path.exists():
        with np.load(path, allow_pickle=False) as cached:
            if set(cached.files) != set(expected) or any(
                cached[k].dtype != v.dtype or not np.array_equal(cached[k], v)
                for k, v in expected.items()
            ):
                raise ValueError(f"Invalid reference cache for case {case}")
    else:
        np.savez(path, **expected)


def run(library, output, memory_mib=4096):
    library = library.resolve(strict=True)
    if memory_mib < 256:
        raise ValueError("Memory ceiling must be at least 256 MiB")
    machine = card(library)
    identity = hash_bytes(encode(machine))
    folder = output / identity
    folder.mkdir(parents=True, exist_ok=True)
    config = folder / "machine.json"
    if config.exists() and config.read_bytes() != encode(machine):
        raise ValueError("Resume machine identity mismatch")
    config.write_bytes(encode(machine))
    for i in range(CASES):
        prepare_reference(folder / f"reference-{i:03}.npz", i)
    groups = []
    with threadpool_limits(limits=1):
        for workers in WORKERS:
            for backend in ("python", "native"):
                groups.append(
                    run_group(
                        folder,
                        library,
                        backend,
                        workers,
                        identity,
                        memory_mib * MIB,
                    ),
                )
    report = dict(
        machine=machine,
        identity=identity,
        memory_ceiling_mib=memory_mib,
        groups=groups,
    )
    report_name = (
        "report-resumed.json" if any(g["resumed"] for g in groups) else "report.json"
    )
    (folder / report_name).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--memory-mib", type=int, default=4096)
    args = parser.parse_args()
    print(run(args.library, args.output, args.memory_mib))
