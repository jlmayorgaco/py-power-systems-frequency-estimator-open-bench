"""Measure the local preprocessing cost of the acquisition-282 repairs.

This post-hoc microbenchmark times only ``acquisition282.repair``. It does not
measure an estimator, establish a performance target, or alter study 282.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time
from typing import Any

import numpy as np
from scripts import acquisition282 as acq

METHODS = ("hold", "linear")
DELAY = 10
GAP = (acq.EVENT - 100, acq.EVENT + 100)


def _input(nominal_hz: int) -> np.ndarray:
    """A deterministic tone with a shared periodic and 20 ms loss pattern."""
    voltage = acq.waveform("tone", 0.375, nominal_hz, acq.labels())
    index = np.arange(acq.N)
    observed = (index * 17 + 3) % 101 != 0
    observed[slice(*GAP)] = False
    return np.where(observed, voltage, np.nan)


def _validate_repair() -> None:
    """Check the registered delay and causal prefix behavior before timing."""
    clean = np.arange(acq.N, dtype=np.float64)
    delayed = acq.repair(clean, "linear", DELAY)
    if not np.array_equal(delayed[DELAY:], clean[:-DELAY]):
        raise AssertionError("linear repair did not apply its registered delay")
    if not np.array_equal(acq.repair(clean, "hold", DELAY), clean):
        raise AssertionError("hold repair changed a complete input")

    damaged = _input(60)
    full = {method: acq.repair(damaged, method, DELAY) for method in METHODS}
    for cut in (1, DELAY, DELAY + 1, acq.EVENT, acq.N - 1):
        changed = damaged.copy()
        changed[cut:] = 123.0
        for method in METHODS:
            prefix = acq.repair(changed, method, DELAY)[:cut]
            if not np.array_equal(prefix, full[method][:cut], equal_nan=True):
                raise AssertionError(f"{method} repair read beyond sample {cut}")


def measure(*, repeats: int = 30, warmups: int = 5, batch: int = 1) -> dict[str, Any]:
    """Return raw paired elapsed and process-CPU timings for both repairs."""
    if repeats < 1 or warmups < 0 or batch < 1:
        raise ValueError("repeats and batch must be positive and warmups nonnegative")
    _validate_repair()

    inputs = {frequency: _input(frequency) for frequency in (50, 60)}
    input_sha256 = {
        str(frequency): hashlib.sha256(values.tobytes()).hexdigest()
        for frequency, values in inputs.items()
    }
    for values in inputs.values():
        for method in METHODS:
            acq.repair(values, method, DELAY)

    raw: list[dict[str, Any]] = []
    for frequency, values in inputs.items():
        for _ in range(warmups):
            for method in METHODS:
                acq.repair(values, method, DELAY)
        for repetition in range(repeats):
            # Alternate order within each frequency to balance warm-cache and
            # scheduling effects without changing the paired input.
            order = METHODS if repetition % 2 == 0 else METHODS[::-1]
            pair: dict[str, Any] = {
                "nominal_hz": frequency,
                "repeat": repetition,
                "order": list(order),
                "input_sha256": input_sha256[str(frequency)],
                "measurements": {},
            }
            for method in order:
                cpu_start = time.process_time_ns()
                wall_start = time.perf_counter_ns()
                for _ in range(batch):
                    result = acq.repair(values, method, DELAY)
                wall_ns = time.perf_counter_ns() - wall_start
                cpu_ns = time.process_time_ns() - cpu_start
                if result.shape != values.shape:
                    raise AssertionError(f"{method} returned an unexpected shape")
                pair["measurements"][method] = {
                    "elapsed_ns": wall_ns,
                    "process_cpu_ns": cpu_ns,
                    "elapsed_ns_per_sample": wall_ns / (batch * len(values)),
                    "process_cpu_ns_per_sample": cpu_ns / (batch * len(values)),
                }
            raw.append(pair)

    return {
        "schema": "acquisition-282-repair-cost-v1",
        "scope": "Post-hoc local microbenchmark of acquisition282.repair only",
        "claim_limit": (
            "Measurements describe this machine and run; they set no threshold, "
            "make no publication claim, and imply no general speedup."
        ),
        "method": {
            "function": "scripts.acquisition282.repair",
            "methods": list(METHODS),
            "nominal_hz": [50, 60],
            "sample_rate_hz": acq.FS,
            "samples_per_input": acq.N,
            "loss_pattern": {
                "kind": "deterministic periodic drops plus fixed 20 ms gap",
                "period_rule": "(sample_index * 17 + 3) % 101 == 0",
                "gap_half_open_samples": list(GAP),
            },
            "linear_delay_samples": DELAY,
            "warmups_per_frequency_and_method": warmups,
            "balanced_order": "alternating hold/linear order by repeat",
            "batch": batch,
            "timed_region": "batch of repair calls excluding input generation and validation",
            "input_sha256": input_sha256,
            "checks": [
                "linear delay equals 10 samples on a complete input",
                "hold preserves a complete input",
                "repair output prefixes are unchanged by later input mutation",
            ],
        },
        "environment": {
            "python": sys.version,
            "numpy": np.__version__,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor() or None,
            "logical_cpu_count": os.cpu_count(),
        },
        "repeats_per_frequency": repeats,
        "raw_paired_measurements": raw,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="JSON output path")
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--batch", type=int, default=2048)
    args = parser.parse_args(argv)
    evidence = measure(repeats=args.repeats, warmups=args.warmups, batch=args.batch)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    print(f"Wrote repair cost evidence: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
