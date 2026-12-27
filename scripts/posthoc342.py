"""Post hoc analyses of the point-on-wave study, written after its result (#342).

Nothing here is registered or confirmatory. It follows the start-up error of
the default RLS for 10 s, changes one part of the start-up at a time, separates
the decimation grid from the start phase and repeats the tone with other
decimation factors. ``--check`` rebuilds the summaries and repeats one seed.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import math
from pathlib import Path
from typing import Any

import numpy as np
from scripts import excursions280 as ex, tail280 as tail, wave342 as study
from scripts.posthoc280 import record

from openfreqbench.application import panel_signals as frozen
from openfreqbench.estimators.registry import EstimatorRegistry

Floats = tail.Floats
Row = ex.Row
EVIDENCE = study.ROOT / "docs/next/evidencia/wave342-posthoc"
FS, N = frozen.FS, 8001
LONG_N = 100_000
WARM_UP = 1000  # Default warm_up_s of metrics/frequency.py, 0.10 s.
SEEDS = 10
CORRECTED = {"startup_policy": "measured-v1", "covariance_policy": "joseph-v1"}
# Name, configuration and factor on the initial covariance.
VARIANTS: dict[str, tuple[dict[str, Any], float]] = {
    "default": ({}, 1.0),
    "measured-v1 only": ({"startup_policy": "measured-v1"}, 1.0),
    "joseph-v1 only": ({"covariance_policy": "joseph-v1"}, 1.0),
    "both": (CORRECTED, 1.0),
    "lambda 0.5": ({"lam": 0.5}, 1.0),
    "initial covariance x 0.01": ({}, 0.01),
}
DECIMATIONS = (10, 20, 25, 50, 100)
# Multiples of 50 keep the decimation grid at the event. The others move it.
REMOVED = (50, 100, 125, 150, 200, 250, 275)
SHIFT_METHODS = ("rls", "RLS.default", "RLS.measured-joseph")
KEYS = {
    "duration": ("method", "phase_deg"),
    "mechanism": ("variant", "phase_deg"),
    "decimation": ("decim", "phase_deg"),
    "shift": ("method", "removed", "phase_deg"),
}


def noise(seed: int, n: int) -> Floats:
    return np.random.default_rng([342, seed]).standard_normal(n)


def tone(phase: float, z: Floats) -> Floats:
    """A 60 Hz tone at 50 dB that starts at ``phase`` degrees."""
    t = np.arange(len(z)) / FS
    level = 10 ** (-50 / 20) / math.sqrt(2)
    return np.sin(2 * np.pi * 60 * t + math.radians(phase)) + level * z


def deliver(
    v: Floats,
    config: dict[str, Any],
    covariance: float = 1.0,
) -> tuple[Floats, tail.Bools]:
    """Run the registered RLS. ``covariance`` scales its initial matrix."""
    model = EstimatorRegistry.build("RLS", dict(config))
    model._P = model._P * covariance  # type: ignore[attr-defined]
    hz, ok = np.empty(len(v)), np.empty(len(v), bool)
    for i, x in enumerate(v.tolist()):
        o = model.update(x, i / FS)
        hz[i], ok[i] = o.frequency_hz, o.valid
    return hz, ok


def window(hz: Floats, ref: Floats | float, skip: int = 0) -> tuple[float, float]:
    """q99 and maximum of the registered window, all samples."""
    error = np.abs(hz - ref)[tail.FIRST - skip : tail.LAST - skip]
    return tail.worst_quantile(error, np.ones(len(error), bool), 0.99), error.max()


def duration(seed: int) -> list[Row]:
    rows: list[Row] = []
    z = noise(seed, LONG_N)
    for method, config in (("default", {}), ("both policies", CORRECTED)):
        for phase in study.PHASES:
            hz, ok = deliver(tone(phase, z), config)
            error = np.abs(hz - 60)
            late = np.flatnonzero(ok & (error > 0.5))
            first = int(np.flatnonzero(ok)[0])
            rows.append(
                dict(
                    method=method,
                    phase_deg=phase,
                    seed=seed,
                    first_valid_sample=first,
                    invalid_after_first=int((~ok[first:]).sum()),
                    last_above_half_hz_s=late[-1] / FS if late.size else 0.0,
                    max_after_warm_up_hz=float(error[WARM_UP:].max()),
                    max_last_second_hz=float(error[-FS:].max()),
                ),
            )
    return rows


def mechanism(seed: int) -> list[Row]:
    rows: list[Row] = []
    z = noise(seed, N)
    for name, (config, scale) in VARIANTS.items():
        for phase in study.PHASES:
            q99, peak = window(deliver(tone(phase, z), config, scale)[0], 60.0)
            rows.append(
                dict(variant=name, phase_deg=phase, seed=seed, q99_hz=q99, max_hz=peak),
            )
    return rows


def decimation(seed: int) -> list[Row]:
    rows: list[Row] = []
    z = noise(seed, N)
    for decim in DECIMATIONS:
        for phase in study.PHASES:
            q99, peak = window(deliver(tone(phase, z), {"decim": decim})[0], 60.0)
            rows.append(
                dict(decim=decim, phase_deg=phase, seed=seed, q99_hz=q99, max_hz=peak),
            )
    return rows


def shift(seed: int) -> list[Row]:
    """Remove samples from the start of F16 and compare with full records.

    One full record has the same phase at the event and the other the same
    phase at the start. The tone has the start of the shortened record.
    """
    z = noise(seed, N)
    configs: dict[str, dict[str, Any]] = {
        "RLS.default": {},
        "RLS.measured-joseph": CORRECTED,
    }

    def q99(method: str, case: str, phase: float, removed: int) -> float:
        v, ref = (x[removed:] for x in record(case, math.radians(phase), z))
        rls = method == "rls"
        hz = ex.rls(v)["delivered"] if rls else deliver(v, configs[method])[0]
        return window(hz, ref, removed)[0]

    rows: list[Row] = []
    for method in SHIFT_METHODS:
        full = {p: q99(method, "F16", p, 0) for p in study.PHASES}
        for removed in REMOVED:
            for phase in study.PHASES:
                start = phase + 360 * 60 * removed / FS
                rows.append(
                    dict(
                        method=method,
                        removed=removed,
                        phase_deg=phase,
                        seed=seed,
                        start_phase_deg=(start + 180) % 360 - 180,
                        q99_hz=q99(method, "F16", phase, removed),
                        same_event_q99_hz=full[phase],
                        same_start_q99_hz=q99(method, "F16", start, 0),
                        tone_same_start_q99_hz=q99(method, "F32", phase, removed),
                    ),
                )
    return rows


STUDIES = {
    "duration": duration,
    "mechanism": mechanism,
    "decimation": decimation,
    "shift": shift,
}


def run(job: tuple[str, int]) -> tuple[str, list[Row]]:
    return job[0], STUDIES[job[0]](job[1])


def simulate(seeds: int, workers: int) -> dict[str, str]:
    jobs = [(name, seed) for name in STUDIES for seed in range(seeds)]
    tables: dict[str, list[Row]] = {name: [] for name in STUDIES}
    with ProcessPoolExecutor(workers) as pool:
        for name, rows in pool.map(run, jobs):
            tables[name].extend(rows)
    return {name: ex.text(rows) for name, rows in tables.items()}


def grouped(name: str, rows: list[dict[str, str]]) -> list[Row]:
    """Median, minimum and maximum over seeds of every measured column."""
    keys = KEYS[name]
    groups: dict[tuple[str, ...], list[dict[str, str]]] = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in keys), []).append(r)
    table: list[Row] = []
    for key, group in groups.items():
        row: Row = dict(role="post hoc", **dict(zip(keys, key, strict=True)))
        row["seeds"] = len(group)
        for column in group[0]:
            if column in (*keys, "seed"):
                continue
            x = np.array([float(r[column]) for r in group])
            row[f"{column}_median"] = float(np.median(x))
            row[f"{column}_min"], row[f"{column}_max"] = float(x.min()), float(x.max())
        table.append(row)
    return table


def distances(rows: list[dict[str, str]]) -> list[Row]:
    """Mean absolute change of log10 q99 against each full record."""
    table: list[Row] = []
    for method in SHIFT_METHODS:
        for removed in REMOVED:
            group = [
                r
                for r in rows
                if r["method"] == method and int(r["removed"]) == removed
            ]
            x = {
                k: np.log10([float(r[k]) for r in group])
                for k in (
                    "q99_hz",
                    "same_event_q99_hz",
                    "same_start_q99_hz",
                    "tone_same_start_q99_hz",
                )
            }
            table.append(
                dict(
                    role="post hoc",
                    method=method,
                    removed=removed,
                    same_decimation_grid=removed % 50 == 0,
                    start_minus_event_deg=(360 * 60 * removed / FS + 180) % 360 - 180,
                    equal_event_distance=float(
                        np.abs(x["q99_hz"] - x["same_event_q99_hz"]).mean(),
                    ),
                    equal_start_distance=float(
                        np.abs(x["q99_hz"] - x["same_start_q99_hz"]).mean(),
                    ),
                    tone_equal_start_distance=float(
                        np.abs(x["q99_hz"] - x["tone_same_start_q99_hz"]).mean(),
                    ),
                ),
            )
    return table


def reduce(tables: dict[str, list[dict[str, str]]]) -> dict[str, str]:
    summaries = {
        f"{name}.csv": ex.text(grouped(name, rows)) for name, rows in tables.items()
    }
    summaries["shift_distances.csv"] = ex.text(distances(tables["shift"]))
    return summaries


def read(folder: Path) -> dict[str, list[dict[str, str]]]:
    return {
        name: study.parse(
            gzip.decompress((folder / f"{name}_by_seed.csv.gz").read_bytes()).decode(),
        )
        for name in STUDIES
    }


def check(folder: Path, workers: int) -> bool:
    stored = read(folder)
    ok = True
    for name, body in reduce(stored).items():
        same = ex.close(body, (folder / name).read_text(encoding="utf-8"), 1e-7, 1e-7)
        print(f"{name}: {'ok' if same else 'DIFFERENT'}")
        ok &= same
    for name, body in simulate(1, workers).items():
        first = ex.text([dict(r) for r in stored[name] if r["seed"] == "0"])
        same = ex.close(body, first, 1e-5, 1e-5)
        print(f"{name}, seed 0 repeated: {'ok' if same else 'DIFFERENT'}")
        ok &= same
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EVIDENCE)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args()
    if args.check:
        raise SystemExit(0 if check(args.output, args.workers) else 1)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, body in simulate(SEEDS, args.workers).items():
        (args.output / f"{name}_by_seed.csv.gz").write_bytes(tail.packed(body))
    for name, body in reduce(read(args.output)).items():
        (args.output / name).write_text(body, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
