"""Replay two accelerated kernels against an externally pinned P03 campaign."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import time

import numpy as np
from scripts.native233 import Native233
from web.panel.coefficients233 import parameters

from openfreqbench.application.panel_protocol import (
    MODULES,
    checkpoint_id,
    file_sha,
    fingerprint,
    plan,
)
from openfreqbench.application.panel_signals import BLOCKS, PRIMARY
from openfreqbench.io.panel import (
    read_plan,
    read_record,
    read_runtime,
    verified_inventory,
)
from openfreqbench.runners import panel

METHODS = ("ipdft", "tft")
ATOL = 1e-8
RTOL = 1e-10


def deviation(actual, expected):
    """No changes in shape, masks, or out-of-tolerance samples are allowed."""
    if (
        np.ma.isMaskedArray(actual)
        or actual.shape != expected.shape
        or actual.dtype != np.float64
        or not np.all(np.isfinite(expected))
        or not np.all(np.isfinite(actual))
        or not np.allclose(actual, expected, atol=ATOL, rtol=RTOL)
    ):
        raise ValueError(
            "Frequency or validity mismatch in a fully supported P03 filter",
        )
    return float(np.max(np.abs(actual - expected)))


def benchmark(args):
    from numba import config as numba_config

    if numba_config.DISABLE_JIT:
        raise ValueError("Reference timing requires Numba JIT")
    started = time.perf_counter()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    lib = Native233(args.library)
    baseline = args.baseline.resolve()
    digest, _, hashes = verified_inventory(baseline, args.expected_sha256)
    contract = read_plan(baseline)
    env = read_runtime(baseline)
    if fingerprint([fingerprint(contract), env, hashes]) != digest:
        raise ValueError("Changed campaign metadata")
    identity = checkpoint_id(fingerprint(contract), env)
    manifest = dict(
        schema="paired-filters-233-v1",
        baseline=digest,
        library=file_sha(args.library),
        machine=platform.platform(),
        runtime=panel.environment(),
        cases=list(PRIMARY),
        blocks=BLOCKS,
        samples=8001,
        methods=METHODS,
        atol=ATOL,
        rtol=RTOL,
        files={},
    )
    manifest.update(
        processor=platform.processor(),
        blas_threads=1,
        source=file_sha(Path(__file__)),
        coefficients_source=file_sha(Path(parameters.__code__.co_filename)),
    )
    with TemporaryDirectory(prefix="ofb-233-") as folder:
        specs = panel.source(args.paper_repo.resolve(), Path(folder))
        if fingerprint(plan(specs)) != fingerprint(contract):
            raise ValueError("Estimator implementation changed")
        panel._init(folder, specs)
        kernels = {}
        for method in METHODS:
            i = MODULES.index(method)
            cls, kw = panel._classes[i]
            obj = cls(**kw)
            code, config = parameters(method, obj)
            kernels[method] = (i, obj, code, config)
        cfg = np.concatenate([x[-1] for x in kernels.values()]).astype("<f8")
        cfg.tofile(root / "coefficients.bin")
        manifest["coefficients"] = file_sha(root / "coefficients.bin")
        warm = read_record(baseline, "F34", 0, identity)
        for idx, obj, code, params in kernels.values():
            deviation(obj.estimate(warm.time, warm.voltage), warm.predictions[idx])
            deviation(lib(code, warm.voltage, params), warm.predictions[idx])
        manifest["setup_s"] = time.perf_counter() - started
        seen = set()
        with (root / "native.csv").open("x", newline="", encoding="utf8") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "case",
                    "block",
                    "method",
                    "sha256",
                    "python_ms",
                    "native_ms",
                    "python_error_hz",
                    "native_error_hz",
                ],
            )
            for block in range(BLOCKS):
                batch = root / f"block-{block:02}.bin"
                with batch.open("xb") as frames:
                    for order, case in enumerate(PRIMARY):
                        key = f"{case}-{block:02}"
                        row = read_record(baseline, case, block, identity)
                        if (
                            row.trace_sha256 != hashes[key]
                            or row.input_sha256 in seen
                            or row.voltage.shape != (8001,)
                            or any(row.failures)
                        ):
                            raise ValueError(f"Ineligible or changed reference {key}")
                        seen.add(row.input_sha256)
                        row.voltage.astype("<f8", copy=False).tofile(frames)
                        for method, (idx, obj, code, params) in kernels.items():
                            y = row.predictions[idx]
                            y.astype("<f8", copy=False).tofile(frames)
                            timings = {}
                            for backend in (
                                ("native", "python")
                                if (block + order) % 2
                                else ("python", "native")
                            ):
                                t = time.perf_counter_ns()
                                if backend == "native":
                                    result = lib(code, row.voltage, params)
                                else:
                                    result = obj.estimate(row.time, row.voltage)
                                elapsed = (time.perf_counter_ns() - t) / 1e6
                                timings[backend] = (elapsed, deviation(result, y))
                            py, nat = timings["python"], timings["native"]
                            writer.writerow(
                                [
                                    case,
                                    block,
                                    method,
                                    row.input_sha256,
                                    py[0],
                                    nat[0],
                                    py[1],
                                    nat[1],
                                ],
                            )
                manifest["files"][batch.name] = file_sha(batch)
                stream.flush()
                print(f"Verified {len(seen)} distinct records", flush=True)
    manifest["elapsed_s"] = time.perf_counter() - started
    manifest["timings"] = file_sha(root / "native.csv")
    (root / "filters.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False),
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("baseline", "paper-repo", "output", "library"):
        parser.add_argument("--" + option, required=True, type=Path)
    parser.add_argument("--expected-sha256", required=True)
    benchmark(parser.parse_args())
