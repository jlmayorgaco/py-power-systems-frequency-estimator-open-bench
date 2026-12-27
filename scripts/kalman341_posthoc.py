"""Post-hoc tables of kalman341-v1. Not registered.

`onset.csv` splits the losses after an initial silence by option. The other
tables were requested by the review, with the results already known. They look
for causes and limits and validate nothing. The registered tables are only read.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
import itertools
from pathlib import Path
import sys
from typing import Any

import numpy as np
from scripts import (
    capture279 as base279,
    capture279_posthoc as batch279,
    kalman341 as study,
)
from scripts.kalman212 import rms_amplitude

from openfreqbench.estimators.registry import EstimatorRegistry

OUTPUT = study.ROOT / "docs/next/evidencia/kalman341-posterior"
SILENCE_SPLIT = 341_400
SILENCE_MS = (20, 30, 50, 100)
LONG, TAIL = 8_000, slice(5_000, 8_000)
Row = study.Row


def onset_job(job: tuple[int, int, int]) -> list[Row]:
    nominal, stratum, block = job
    d = study.draw(study.STRESS, stratum, block)
    v = study.signal(d, nominal, "onset")
    rows = []
    for arm in study.DEFAULT:
        config = {**study.OPTIONS[arm], "nominal_hz": float(nominal)}
        hz, valid = study.track("UKF", config, v)
        score = base279.score(hz, valid, study.truth_hz(d, nominal, "onset"))
        rows.append({"nominal": nominal, "arm": arm, "lost": 1 - score["captured"]})
    return rows


def onset(run: Callable[..., Iterable[list[Row]]]) -> list[Row]:
    blocks = range(study.FEW_BLOCKS)
    jobs = itertools.product(study.NOMINALS, range(study.STRATA), blocks)
    return grouped(run(onset_job, jobs), ("nominal", "arm"))


def grouped(parts: Iterable[list[Row]], keys: tuple[str, ...]) -> list[Row]:
    """Counts per cell, and the maximum of every column ending in `_max`."""
    cells: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
    for r in (row for part in parts for row in part):
        cells[tuple(r[k] for k in keys)].append(r)
    out = []
    for key, rows in cells.items():
        row = {f"post_hoc_{k}": x for k, x in zip(keys, key, strict=True)}
        row["post_hoc_trials"] = len(rows)
        for name in rows[0]:
            if name not in keys:
                merge = max if name.endswith("_max") else sum
                row[f"post_hoc_{name}"] = merge(r[name] for r in rows)
        out.append(row)
    return out


def silence_job(job: tuple[int, int, int, int]) -> list[Row]:
    """Exact zeros, then a 40 dB tone. Scored from 500 to 800 ms."""
    nominal, ms, stratum, block = job
    rng = np.random.default_rng([SILENCE_SPLIT, stratum, block])
    quadrant, tercile = divmod(stratum, 3)
    phase = -np.pi + (quadrant + rng.uniform()) * np.pi / 2
    peak = 0.65 + (tercile + rng.uniform()) * 0.2
    offset = -2 + 4 * rng.uniform()
    truth = 78.0 if nominal == 80 else nominal + offset
    v = peak * np.sin(phase + 2 * np.pi * truth * np.arange(LONG) / study.FS)
    v += peak / (100 * np.sqrt(2)) * rng.standard_normal(LONG)
    v[: 10 * ms] = 0.0
    rows = []
    for arm in study.DEFAULT:
        config = {**study.OPTIONS[arm], "nominal_hz": float(nominal)}
        hz, valid = study.track("UKF", config, v)
        wrong = np.abs(hz - truth) > base279.CAPTURE_HZ
        rows.append(
            {
                "nominal": nominal,
                "silence_ms": ms,
                "arm": arm,
                "lost": int(not (valid & ~wrong)[TAIL].all()),
                "valid_and_wrong_in_window": int((valid & wrong)[TAIL].any()),
                "wrong_valid_ms_max": float((valid & wrong).sum() / 10),
            },
        )
    return rows


def silence(run: Callable[..., Iterable[list[Row]]]) -> list[Row]:
    jobs = itertools.product((50, 60, 80), SILENCE_MS, range(study.STRATA), range(4))
    return grouped(run(silence_job, jobs), ("nominal", "silence_ms", "arm"))


def floors(_: Callable[..., Iterable[list[Row]]]) -> list[Row]:
    """Fixed limits in the reference arm, on the 720 confirmation draws.

    Uses the batched copy of the UKF from #279.
    """
    blocks = itertools.product(range(study.STRATA), range(study.BLOCKS))
    draws = [study.draw(study.CONFIRMATION, s, b) for s, b in blocks]
    limits = {
        50: (50 / 3, 18.0, 20.0, 25.0),
        60: (20.0, 22.0, 23.0, 24.0, 27.0, 30.0, 35.0),
    }
    out = []
    for nominal in study.NOMINALS:
        v = np.array([study.signal(d, nominal, "tone") for d in draws]).T
        truth = np.array([study.truth_hz(d, nominal, "tone") for d in draws])
        peak = np.array([rms_amplitude(x, nominal) for x in v.T]).T
        for floor, start in itertools.product(limits[nominal], ("below", "nominal")):
            hz = batch279.batch_ukf(
                v,
                peak,
                nominal + study.STARTS[start],
                floor_hz=floor,
            )
            kept = batch279.captured(hz, truth)
            out.append(
                {
                    "post_hoc_nominal": nominal,
                    "post_hoc_floor_hz": floor,
                    "post_hoc_start": start,
                    "post_hoc_trials": len(kept),
                    "post_hoc_lost": int((~kept).sum()),
                },
            )
    return out


def filters_job(job: tuple[str, int, int]) -> list[Row]:
    """The tuned UKF pair in another filter. 60 Hz, start 10 Hz below."""
    method, stratum, block = job
    d = study.draw(study.CONFIRMATION, stratum, block)
    v, truth = study.signal(d, 60, "tone"), study.truth_hz(d, 60, "tone")
    hits = {}
    for arm in study.PRIMARY:
        config = {**study.TUNED, **study.OPTIONS[arm], "initial_hz": 50.0}
        amplitude = rms_amplitude(v, 60) if arm in ("base", "floor") else None
        out = study.track(method, config, v, amplitude)
        hits[arm] = base279.score(*out, truth)["captured"]
    return [
        {
            "method": method,
            "arm": arm,
            "lost": 1 - hit,
            "newly_lost": int(hits["base"] and not hit),
        }
        for arm, hit in hits.items()
    ]


def filters(run: Callable[..., Iterable[list[Row]]]) -> list[Row]:
    jobs = itertools.product(study.FILTERS, range(study.STRATA), range(20))
    return grouped(run(filters_job, jobs), ("method", "arm"))


def band_job(job: tuple[str, str, str, float]) -> list[Row]:
    """Valid outputs from 300 to 600 ms for a tone below the band, nominal 80 Hz."""
    method, pair, amplitude, floor = job
    out = []
    for tone in (5, 10, 15, 20, 25, 28, 30, 33):
        config = {"nominal_hz": 80.0, **(study.TUNED if pair == "tuned" else {})}
        config |= study.RMS if amplitude == "rms" else {}
        est: Any = EstimatorRegistry.build(method, config)
        est._start = est._start._replace(floor_hz=floor)
        v = np.sin(2 * np.pi * tone * np.arange(6_000) / study.FS + 0.3)
        valid = [est.update(float(x)).valid for x in v][3_000:]
        out.append(
            {
                "method": method,
                "pair": pair,
                "amplitude": amplitude,
                "floor_hz": floor,
                "with_valid_output": int(any(valid)),
                "valid_fraction_max": float(np.mean(valid)),
            },
        )
    return out


def band(run: Callable[..., Iterable[list[Row]]]) -> list[Row]:
    limits = (20.0, 30.0, 35.0, 40.0)
    jobs = itertools.product(
        study.FILTERS,
        ("default", "tuned"),
        ("legacy", "rms"),
        limits,
    )
    keys = ("method", "pair", "amplitude", "floor_hz")
    return grouped(run(band_job, jobs), keys)


def lock_job(job: tuple[float, int]) -> list[Row]:
    """A draw of the review: 78 Hz after 100 ms of silence, nominal 80 Hz."""
    floor, seed = job
    rng = np.random.default_rng([31, seed])
    rng.uniform(-2, 2)  # Unused offset, kept so that the draws match.
    peak = rng.uniform(0.65, 1.25)
    angle = rng.uniform(0, 6.283) + 2 * np.pi * 78 * np.arange(LONG) / study.FS
    v = peak * np.sin(angle) + rng.normal(0, peak / 141.4, LONG)
    v[:1_000] = 0.0
    est: Any = EstimatorRegistry.build("UKF", {"nominal_hz": 80.0, **study.RMS})
    est._start = est._start._replace(floor_hz=floor)
    outputs = [est.update(float(x)) for x in v]
    valid = np.array([o.valid for o in outputs])
    wrong = np.abs([o.frequency_hz - 78 for o in outputs]) > base279.CAPTURE_HZ
    return [
        {
            "floor_hz": floor,
            "lost": int(not (valid & ~wrong)[TAIL].all()),
            "valid_and_wrong_in_window": int((valid & wrong)[TAIL].any()),
            "wrong_valid_ms_max": float((valid & wrong).sum() / 10),
        },
    ]


def locks(run: Callable[..., Iterable[list[Row]]]) -> list[Row]:
    return grouped(
        run(lock_job, itertools.product((40.0, 30.0), range(48))),
        ("floor_hz",),
    )


TABLES = {
    "onset.csv": onset,
    "silence.csv": silence,
    "floors.csv": floors,
    "filters.csv": filters,
    "band.csv": band,
    "locks.csv": locks,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--only", choices=TABLES)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    problems = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name, build in TABLES.items():
            if args.only not in (None, name):
                continue
            rows = build(pool.map)
            if args.check:
                stored = base279.read_csv(args.output / name)
                found = base279.differences(stored, rows, 1e-4)
                problems += len(found)
                print(name, found or "matches", flush=True)
            else:
                base279.write_csv(args.output / name, rows)
                print(name, len(rows), "rows", flush=True)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
