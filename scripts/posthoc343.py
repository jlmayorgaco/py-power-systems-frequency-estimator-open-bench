"""Post-hoc analyses of #343, written after the registered run and its review.

They are not part of freshness343-v1 and have no registered expectation.

``--tones FOLDER`` writes the updates that pure tones outside 40 to 80 Hz give.
``--check FOLDER`` recalculates that table. ``--cost`` times the declaration on
this machine; its result is not stored as a table because it is not portable.
"""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Callable
import csv
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any
from unittest.mock import patch

import numpy as np
from scripts import freshness343 as study

from openfreqbench.estimators.common.freshness import FrameFreshness

TABLE = "posthoc-343-tones.csv"
TONES_HZ = (10, 20, 30, 90, 100, 120, 150, 200, 300)
SAMPLES = 10_000


def tone(frequency_hz: float) -> study.Floats:
    """Unit tone without noise, phase 0.3 rad, one second at 10 kHz."""
    return np.sin(2 * np.pi * frequency_hz * study.TIMES[:SAMPLES] + 0.3)


def row(variant: study.Variant, frequency_hz: float) -> dict[str, Any]:
    result, _ = study.collect(variant, tone(frequency_hz))
    _, hop, first = variant.frame()
    index = [i for i, _ in study.updates(result)]
    hz = result.trace.frequency_hz[index]
    return {
        "variant": variant.name,
        "tone_hz": frequency_hz,
        "frames": len(range(first, SAMPLES, hop)),
        "updates": len(index),
        "updated_min_hz": f"{hz.min():.3f}" if index else "",
        "updated_median_hz": f"{np.median(hz):.3f}" if index else "",
        "updated_max_hz": f"{hz.max():.3f}" if index else "",
        "historical_availability": f"{result.historical_valid.mean():.4f}",
    }


def tones() -> list[dict[str, Any]]:
    return [row(v, f) for v in study.VARIANTS for f in TONES_HZ]


def differences(folder: Path) -> list[str]:
    with (folder / TABLE).open(encoding="utf-8", newline="") as stream:
        stored = list(csv.DictReader(stream))
    new = [{k: str(v) for k, v in item.items()} for item in tones()]
    if len(stored) != len(new):
        return [f"{len(stored)} stored rows, {len(new)} new"]
    found = []
    for old, item in zip(stored, new, strict=True):
        for key, value in item.items():
            same = old[key] == value
            if key.startswith("updated_") and old[key] and value:
                same = abs(float(old[key]) - float(value)) <= 2e-3
            if not same:
                found.append(f"{item['variant']} {item['tone_hz']} Hz {key}")
    return found


def per_call_us(call: Callable[[], object], calls: int, repeats: int = 15) -> str:
    """Return the minimum, median and maximum time of a call in microseconds."""
    times = []
    for _ in range(repeats):
        start = perf_counter()
        for _ in range(calls):
            call()
        times.append(1e6 * (perf_counter() - start) / calls)
    return f"{min(times):.3f} / {median(times):.3f} / {max(times):.3f}"


def cost() -> None:
    """Time the parts, then ``update()`` with and without them, interleaved."""
    print("microseconds, minimum / median / maximum of 15 repeats")
    voltage = study.base.signal("ramp", 60, 1)[0].tolist()
    print("hold():", per_call_us(FrameFreshness(512).hold, 100_000))
    for size in (512, 1024):
        state = FrameFreshness(size, zero_ends=True)
        samples = deque(voltage[:size], maxlen=size)
        print(
            f"frame() with {size} samples:",
            per_call_us(lambda s=state, x=samples: s.frame(x, True), 500),
        )
    for name in ("IpDFT", "FFTPeak", "WLS"):
        variant = study.Variant(name)

        def run(chosen: study.Variant = variant) -> float:
            method = chosen.build()
            start = perf_counter()
            for sample in voltage:
                method.update(sample)
            return 1e6 * (perf_counter() - start) / len(voltage)

        on, off = [], []
        for _ in range(15):
            on.append(run())
            with (
                patch.object(FrameFreshness, "hold", lambda self: None),
                patch.object(FrameFreshness, "frame", lambda self, *a: None),
            ):
                off.append(run())
        extra = [a - b for a, b in zip(on, off, strict=True)]
        for label, values in (("on", on), ("no-op", off), ("paired extra", extra)):
            print(
                f"{name} update() per sample, {label}: {min(values):.3f} / "
                f"{median(values):.3f} / {max(values):.3f}",
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--tones", type=Path, help="existing folder without the table")
    action.add_argument("--check", type=Path, help="folder with the stored table")
    action.add_argument("--cost", action="store_true")
    args = parser.parse_args()
    if args.cost:
        cost()
    elif args.check:
        if found := differences(args.check):
            raise SystemExit("\n".join(found))
        print("1 post-hoc table reproduced")
    else:
        rows = tones()
        with (args.tones / TABLE).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
