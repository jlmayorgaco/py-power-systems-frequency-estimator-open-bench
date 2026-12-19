"""Count solver calls on F34 without JIT. Never mix these times with production."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import numpy as np

from openfreqbench.application.panel_protocol import checkpoint_id, fingerprint
from openfreqbench.io.panel import read_plan, read_record, read_runtime
from openfreqbench.runners import panel


def wrap(func, stats):
    def timed(matrix, *args, **kwargs):
        key = "x".join(str(s) for s in matrix.shape)
        row = stats.setdefault(key, dict(calls=0, errors=0, ns=0))
        row["calls"] += 1
        start = time.perf_counter_ns()
        try:
            return func(matrix, *args, **kwargs)
        except Exception:
            row["errors"] += 1
            raise
        finally:
            row["ns"] += time.perf_counter_ns() - start

    return timed


def measure(index, record):
    counters = {}
    estimator, config = panel._classes[index]
    with ExitStack() as stack:
        for name in ("svd", "lstsq", "eigvals"):
            counters[name] = {}
            stack.enter_context(
                patch.object(
                    np.linalg,
                    name,
                    wrap(getattr(np.linalg, name), counters[name]),
                ),
            )
        start = time.perf_counter_ns()
        out = panel._predict(index, estimator, config, record.time, record.voltage)
        elapsed = time.perf_counter_ns() - start
    truth = record.predictions[index]
    if out.shape != truth.shape or not np.isfinite(truth).any():
        raise ValueError("Invalid comparison shape or unsupported baseline")
    common = np.isfinite(out) & np.isfinite(truth)
    masks = bool(np.array_equal(np.isfinite(out), np.isfinite(truth)))
    if not common.any() or not any(counters.values()):
        raise ValueError("No common predictions or no observed solver calls")
    return dict(
        method=panel.MODULES[index],
        calls=counters,
        measured_ns=elapsed,
        matching_masks=masks,
        shared=int(common.sum()),
        max_drift_hz=float(np.max(np.abs(out[common] - truth[common]))),
        matches=masks
        and bool(np.allclose(out[common], truth[common], atol=1e-8, rtol=1e-10)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-repo", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get("NUMBA_DISABLE_JIT") != "1":
        parser.error("Use an isolated process with NUMBA_DISABLE_JIT=1")
    if args.output.exists():
        raise FileExistsError(args.output)
    plan = read_plan(args.baseline)
    identity = checkpoint_id(fingerprint(plan), read_runtime(args.baseline))
    record = read_record(args.baseline, "F34", 0, identity)
    with TemporaryDirectory(prefix="ofb-solver-") as tmp:
        folder = Path(tmp).resolve()
        specs = panel.source(args.paper_repo.resolve(), folder)
        panel._init(str(folder), specs)
        rows = [
            measure(panel.MODULES.index(name), record)
            for name in ("prony", "koopman", "esprit")
        ]
    result = dict(
        scope="F34-00, NUMBA_DISABLE_JIT=1, isolated instrumented NumPy calls",
        p03=plan["revision"],
        input_sha256=record.input_sha256,
        python=platform.python_version(),
        numpy=np.__version__,
        methods=rows,
    )
    with args.output.open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
