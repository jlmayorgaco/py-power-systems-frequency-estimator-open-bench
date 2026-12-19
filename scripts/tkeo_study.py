"""Compare untouched P03 calls, backward streaming and the centered estimator."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from importlib import import_module
import math
from multiprocessing import get_context
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scripts.outlier_audit import RECORDS, record
from scripts.stream_panel import (
    POST,
    PROFILE,
    Output,
    checked_input,
    score,
    seal,
    summarize,
    table,
)
from threadpoolctl import threadpool_limits

from openfreqbench.application.panel_protocol import (
    MODULES,
    file_sha,
    fingerprint,
    plan,
)
from openfreqbench.application.panel_signals import BLOCKS, PRIMARY
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    FRESH,
    TKEOBackwardV1,
)
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.runners.panel import environment, source

METHODS = ("p03_full", "p03_scalar", "p03_64", "p03_257", "backward_v1", "centered")
TOL = 1e-8


def historical(folder, spec):
    sys.path.insert(0, str(folder))
    try:
        module = import_module("estimators.tkeo")
        if Path(module.__file__).resolve() != folder / "estimators" / "tkeo.py":
            raise ValueError("Unexpected TKEO source")
        return partial(getattr(module, spec["estimator_class"]), **spec["defaults"])
    finally:
        sys.path.remove(str(folder))


def _init(folder, spec):
    global _factory
    _factory = historical(folder, spec)


def partition(estimator, voltage, size):
    if size == 1:
        values = [estimator.update(float(z)) for z in voltage]
        return tuple(
            np.asarray(x, dtype=dt)
            for x, dt in zip(
                zip(*values, strict=True),
                (float, bool, np.uint8),
                strict=True,
            )
        )
    chunks = []
    rng = np.random.default_rng(252)
    start = 0
    while start < len(voltage):
        count = size or int(rng.integers(1, 311))
        chunks.append(estimator.process_block(voltage[start : start + count]))
        start += count
    return tuple(np.concatenate(part) for part in zip(*chunks, strict=True))


def verify(voltage, baseline, sizes):
    stream = TKEOBackwardV1()
    full = stream.process_block(voltage)
    np.testing.assert_allclose(full[0], baseline, rtol=0, atol=TOL)
    for size in sizes:
        other = TKEOBackwardV1()
        output = partition(other, voltage, size)
        for a, b in zip(full, output, strict=True):
            np.testing.assert_array_equal(a, b)
        if stream.snapshot() != other.snapshot():
            raise ValueError(f"State mismatch for partition {size}")
    _, valid, codes = full
    np.testing.assert_array_equal(valid, np.maximum.accumulate(codes == FRESH))
    np.testing.assert_array_equal(
        np.bincount(codes, minlength=5),
        stream.snapshot().counts,
    )
    return full


def _old_blocks(factory, v, size):
    model = factory()
    if size == 1:
        return np.array([model.step(float(x)) for x in v])
    return np.concatenate(
        [model.step_vectorized(v[i : i + size]) for i in range(0, len(v), size)],
    )


def centered(v):
    """Count accepted internal candidates separately from the rolling mean."""
    model = EstimatorRegistry.build("TKEO_DESA2")
    hz = np.empty(len(v))
    valid = np.zeros(len(v), dtype=bool)
    fresh = np.zeros(len(v), dtype=bool)
    for i, z in enumerate(v):
        previous = model.last_valid_f
        result = model.update(float(z))
        hz[i], valid[i] = result.frequency_hz, result.valid
        if i < 4:
            continue
        a, b, c, d, e = model.buf
        px = c**2 - b * d
        if px > 1e-4:
            py = (d - b) ** 2 - (c - a) * (e - c)
            arg = 1 - py / (2 * px)
            if -1 <= arg <= 1:
                raw = 0.5 * math.acos(arg) / model._dt / (2 * math.pi)
                fresh[i] = 40 <= raw <= 80 and (i == 4 or abs(raw - previous) <= 5)
        if not fresh[i] and previous != model.last_valid_f:
            raise ValueError("Unexpected centered estimator transition")
    return Output(hz, valid, fresh)


def _task(job):
    directory, folder, case, block = job
    v, ref, key, base = checked_input(directory, case, block, "tkeo")
    hz, valid, codes = verify(v, base, (1, 64, 257))
    old = [base] + [_old_blocks(_factory, v, size) for size in (1, 64, 257)]
    streams = {
        method: Output(x, np.isfinite(x))
        for method, x in zip(METHODS[:4], old, strict=True)
    }
    streams["backward_v1"] = Output(hz, valid, codes == FRESH)
    streams["centered"] = centered(v)
    rows = score(case, block, key, ref, streams)
    for row in rows:
        values = streams[row["method"]].hz
        diff = np.abs(values - base)
        row.update(
            max_delta_vs_full=float(diff.max()),
            differences=int((diff > TOL).sum()),
        )
        if row["method"] == "backward_v1":
            for i, name in enumerate(
                ("startup", "accepted", "energy", "domain", "range"),
            ):
                row[name] = int(np.sum(codes[POST] == i))
    file = folder / "traces" / f"{case}-{block:02d}.npz"
    np.savez_compressed(
        file,
        backward_hz=hz,
        codes=codes,
        valid=valid,
        centered_hz=streams["centered"].hz,
        centered_valid=streams["centered"].valid,
        centered_accepted=streams["centered"].fresh,
        scalar=old[1],
        block64=old[2],
        block257=old[3],
    )
    return rows, dict(file=file.name, sha256=file_sha(file))


def controls(factory):
    rows = []
    for case in RECORDS:
        t, v, _, _ = record(case)
        base = factory().estimate(t, v)
        hz, valid, codes = verify(v, base, (1, 2, 3, 4, 64, 257, 0))
        historical_scalar = _old_blocks(factory, v, 1)
        delta = np.abs(historical_scalar - base)
        chunks = {}
        for size in (64, 257):
            change = np.abs(_old_blocks(factory, v, size) - base)
            chunks[f"block{size}_max_hz"] = float(change.max())
            chunks[f"block{size}_peak_index"] = (
                int(change.argmax()) if (change > TOL).any() else None
            )
        rows.append(
            dict(
                case=case,
                **chunks,
                scalar_differences=int((delta > TOL).sum()),
                scalar_peak_delta_hz=float(delta.max()),
                backward_peak_delta_hz=float(np.abs(hz - base).max()),
                valid=int(valid.sum()),
                fresh=int((codes == FRESH).sum()),
            ),
        )
    return rows


def run(repo, directory, folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "traces").mkdir()
    runtime = environment()
    with TemporaryDirectory(prefix="ofb252-") as tmp, threadpool_limits(limits=1):
        root = Path(tmp).resolve()
        specs = source(repo, root)
        if fingerprint(plan(specs)) != PROFILE:
            raise ValueError("Unexpected P03 identity")
        spec = specs[MODULES.index("tkeo")]
        short = controls(historical(root, spec))
        table(folder / "controls.csv", short)
        print("Verified 15 short records", flush=True)
        jobs = ((directory, folder, c, b) for b in range(BLOCKS) for c in PRIMARY)
        rows, checks = [], []
        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=get_context("spawn"),
            initializer=_init,
            initargs=(root, spec),
        ) as pool:
            for trial, stamp in pool.map(_task, jobs, chunksize=4):
                rows.extend(trial)
                checks.append(stamp)
                if len(checks) % 200 == 0:
                    print(len(checks), flush=True)
    table(folder / "traces.csv", checks)
    summary = summarize(rows, METHODS, folder)
    summary.update(
        study="252-v1",
        spec=spec,
        runtime=runtime,
        partitions=[1, 64, 257],
        max_backward_delta_hz=max(
            r["max_delta_vs_full"] for r in rows if r["method"] == "backward_v1"
        ),
    )
    seal(folder, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", type=Path, required=True)
    parser.add_argument("--traces", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run(args.paper_repo, args.traces, args.output, args.workers)
