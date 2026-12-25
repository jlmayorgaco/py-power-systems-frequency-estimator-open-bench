"""Evidence for docs/next/ENERGIA312.md: the "explained-refill-v2" mask of #312.

The records, the threshold grid, the selection rule and the criteria come from
docs/next/protocols/energy312-v2.json. The first protocol, energy312.json, found
no threshold. Both were pushed before their records were generated.

``calibrate DIR`` tabulates the reject and keep records over the threshold grid
and prints the selected threshold. ``first DIR`` repeats the failed calibration
of the first protocol and prints the errors behind it. ``confirm DIR`` applies the committed policy to
the confirmation records and prints each criterion.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import partial
import itertools
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
from scripts.validity304 import CORRECTIONS, describe, formatted, settings, stream

from openfreqbench.estimators.common import validity
from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = Path(__file__).resolve().parents[1]
FIRST, PROTOCOL = (
    json.loads((ROOT / "docs/next/protocols" / name).read_text(encoding="utf-8"))
    for name in ("energy312.json", "energy312-v2.json")
)
FS = 10_000.0
NOMINAL_HZ = 60.0
BAND_HZ = (40.0, 80.0)
OLD, NEW = "in-band-v1", PROTOCOL["policy"]
GRID = tuple(PROTOCOL["threshold_grid"])
MAX_REJECT = 0.01
MIN_KEEP = 0.95
GAP_TOLERANCE_HZ = 1e-6

Array = np.ndarray[Any, Any]
Row = dict[str, Any]
CONFIGURATIONS: list[tuple[str, Row]] = [
    (method, option)
    for method, correction in CORRECTIONS.items()
    for option in ({}, correction)
]


def build(method: str, config: Row, policy: str) -> Any:
    base = settings(method, NOMINAL_HZ, config)
    return EstimatorRegistry.build(method, {**base, "validity_policy": policy})


def window_length(method: str, config: Row) -> int:
    """Return N, the number of samples in the analysed window."""
    estimator = build(method, config, OLD)
    latency = int(estimator.structural_latency_samples())
    return latency + 1 if method in ("IpDFT", "FFTPeak") else latency


def support_length(method: str, config: Row) -> int:
    """Return L, the number of samples that one estimate depends on."""
    n = window_length(method, config)
    return n + int(config.get("phase_avg", 8)) if method == "RDFT" else n


def resolvable(hz: float, window: int) -> bool:
    """Return whether an outside tone is at least one bin away from the band."""
    return max(BAND_HZ[0] - hz, hz - BAND_HZ[1]) >= FS / window


def tone(hz: float, samples: int, phase: float) -> Array:
    return np.sin(2 * np.pi * hz * np.arange(samples) / FS + phase)


def noise(rng: np.random.Generator, samples: int, snr_db: float) -> Array:
    """White noise for a tone of unit amplitude."""
    return np.sqrt(0.5) * 10 ** (-snr_db / 20) * rng.standard_normal(samples)


def no_tone(kind: str, n: int, rng: np.random.Generator) -> Array:
    """Return one reject record that is not a stationary tone."""
    index = np.arange(n)
    if kind == "ulp_steps":
        return np.where(index % 97 == 0, np.nextafter(1.0, 2.0), 1.0)
    if kind == "small_steps":
        return np.where(index % 97 == 0, 1.0 + 1e-4, 1.0)
    if kind == "decay":
        return np.exp(-index / 300.0)
    if kind == "ramp":
        return index / FS
    if kind == "white_noise":
        return rng.standard_normal(n)
    if kind == "ar1_noise":
        drive, out, last = rng.standard_normal(n), np.empty(n), 0.0
        for i, value in enumerate(drive):
            last = 0.95 * last + value
            out[i] = last
        return out
    if kind == "random_walk":
        return np.cumsum(rng.standard_normal(n))
    if kind == "random_levels":
        lengths = rng.integers(200, 801, size=n // 200 + 1)
        return np.repeat(rng.standard_normal(lengths.size), lengths)[:n]
    if kind == "impulses":
        return np.where(rng.random(n) < 0.01, rng.standard_normal(n), 0.0)
    if kind == "slow_decay":
        tau = np.exp(rng.uniform(np.log(100.0), np.log(3000.0)))
        return np.exp(-index / tau)
    if kind == "outside_chirp":
        time, rate = index / FS, (400.0 - 130.0) / (n / FS)
        phase = rng.uniform(0, 2 * np.pi)
        return np.sin(2 * np.pi * (130.0 * time + 0.5 * rate * time**2) + phase)
    raise ValueError(f"Unknown record: {kind}")


def with_tone(kind: str, hz: float, snr_db: float, n: int, rng: Any) -> Array:
    """Return one keep record."""
    voltage = tone(hz, n, rng.uniform(0, 2 * np.pi))
    if kind == "harmonics":
        for order, level in ((3, 0.05), (5, 0.04), (7, 0.03)):
            voltage = voltage + level * tone(order * hz, n, rng.uniform(0, 2 * np.pi))
    elif kind == "small_offset":
        voltage = voltage + 0.05
    elif kind != "noisy_tone":
        raise ValueError(f"Unknown record: {kind}")
    return voltage + noise(rng, n, snr_db)


def records(spec: Row) -> list[tuple[str, str, dict[str, float], Array]]:
    """Return (role, class, attributes, voltage) for every record of a stage."""
    n = spec["samples"]
    found = []
    roles = [("reject", c) for c in spec["reject"]] + [
        ("keep", c) for c in spec["keep"]
    ]
    for index, (role, entry) in enumerate(roles):
        kind = entry["class"]
        cases = itertools.product(
            entry.get("frequencies_hz", [None]),
            entry.get("snr_db", [40]),
            range(entry["repetitions"]),
        )
        for repetition, (hz, snr_db, _) in enumerate(cases):
            rng = np.random.default_rng([spec["seed"], index, repetition])
            about: dict[str, float] = {}
            if role == "keep":
                about = {"hz": hz, "snr_db": snr_db}
                voltage = with_tone(kind, hz, snr_db, n, rng)
            elif kind == "outside_tone":
                about = {"hz": hz}
                voltage = tone(hz, n, rng.uniform(0, 2 * np.pi))
            else:
                voltage = no_tone(kind, n, rng)
            found.append((role, kind, about, voltage))
    return found


def gated(method: str, config: Row, voltage: Array) -> tuple[Array, Array]:
    """Return the mask without the ratio test, and the ratio held per sample."""
    estimator = build(method, config, NEW)
    held = [0.0]

    def record(*args: Any) -> bool:
        held[0] = validity.explained_ratio(*args)
        return True

    estimator._refill.explains = record
    mask, ratio = np.empty(len(voltage), dtype=bool), np.empty(len(voltage))
    for i, value in enumerate(voltage):
        mask[i] = estimator.update(float(value), i / FS).valid
        ratio[i] = held[0]
    return mask, ratio


Record = tuple[str, str, dict[str, float], Array]


def _measure(task: tuple[str, Row, Record], first: int, sweep: bool) -> Row | None:
    method, config, (role, kind, about, voltage) = task
    window = window_length(method, config)
    if kind == "outside_tone" and not resolvable(about["hz"], window):
        return None
    hz, old = stream(build(method, config, OLD), voltage)
    # Reject records have no reference, so none of their samples is accurate.
    reference = about["hz"] if role == "keep" else np.nan
    error = np.abs(hz - reference)
    accurate = old & (error <= FS / (2 * window))
    row: Row = {
        "method": method,
        "options": describe(config),
        "role": role,
        "class": kind,
        "snr_db": about.get("snr_db"),
        "scored": len(voltage) - first,
        "old": int(np.sum(old[first:])),
        "accurate_old": int(np.sum(accurate[first:])),
    }
    if sweep:
        mask, ratio = gated(method, config, voltage)
        kept = ratio[first:][mask[first:]]
        good = ratio[first:][(mask & accurate)[first:]]
        row["ratios"], row["errors"] = kept, error[first:][mask[first:]]
        row["new"] = [int(np.sum(kept >= t)) for t in GRID]
        row["accurate_new"] = [int(np.sum(good >= t)) for t in GRID]
    else:
        _, new = stream(build(method, config, NEW), voltage)
        if np.any(new & ~old):
            raise RuntimeError(f"{method}: {NEW} adds samples to {OLD}")
        row["new"] = int(np.sum(new[first:]))
        row["accurate_new"] = int(np.sum((new & accurate)[first:]))
    return row


def measure(spec: Row, jobs: int, sweep: bool) -> list[Row]:
    tasks = [
        (method, config, record)
        for method, config in CONFIGURATIONS
        for record in records(spec)
    ]
    work = partial(_measure, first=spec["scored_from"], sweep=sweep)
    with ProcessPoolExecutor(jobs) as pool:
        return [r for r in pool.map(work, tasks, chunksize=8) if r is not None]


def grouped(rows: list[Row], *keys: str) -> list[tuple[tuple[Any, ...], list[Row]]]:
    groups: dict[tuple[Any, ...], list[Row]] = {}
    for row in rows:
        groups.setdefault(tuple(row[k] for k in keys), []).append(row)
    return list(groups.items())


def calibration_table(rows_in: list[Row]) -> list[Row]:
    """One row per configuration, class and SNR, over the threshold grid.

    ``at_T`` is the valid fraction for reject records and the retained coverage
    for keep records. ``accurate_at_T`` is the retained accurate coverage.
    """
    table = []
    keys = ("method", "options", "role", "class", "snr_db")
    for key, rows in grouped(rows_in, *keys):
        ratios = np.concatenate([r["ratios"] for r in rows])
        scored, old = (sum(r[k] for r in rows) for k in ("scored", "old"))
        kept = np.sum([r["new"] for r in rows], axis=0)
        accurate = sum(r["accurate_old"] for r in rows)
        good = np.sum([r["accurate_new"] for r in rows], axis=0)
        base = scored if key[2] == "reject" else old
        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "records": len(rows),
                "scored": scored,
                "valid_in_band": old,
                "valid_refilled": ratios.size,
                "min_ratio": float(ratios.min()) if ratios.size else None,
                "max_ratio": float(ratios.max()) if ratios.size else None,
                **{f"at_{t}": float(k / base) for t, k in zip(GRID, kept, strict=True)},
                "accurate_in_band": accurate,
                **{
                    f"accurate_at_{t}": float(k / accurate) if accurate else None
                    for t, k in zip(GRID, good, strict=True)
                },
            },
        )
    return table


def select(table: list[Row], first: bool = False) -> tuple[float | None, list[str]]:
    """Apply the registered selection of the second (or first) protocol."""
    base, column = (
        ("valid_in_band", "at") if first else ("accurate_in_band", "accurate_at")
    )
    text = []
    clean = [
        t
        for t in GRID
        if all(float(r[f"at_{t}"]) == 0.0 for r in table if r["role"] == "reject")
    ]
    text.append(f"thresholds that reject every record: {clean}")
    if not clean or clean[0] == GRID[-1]:
        return None, [*text, "no threshold satisfies steps 1 and 2"]
    chosen = GRID[GRID.index(clean[0]) + 1]
    keep = [r for r in table if r["role"] == "keep"]
    worst = 1.0
    for key, rows in grouped(keep, "method", "options"):
        old = sum(int(r[base]) for r in rows)
        kept = sum(float(r[f"{column}_{chosen}"]) * int(r[base]) for r in rows)
        text.append(f"{' '.join(key)}: retained {kept / old:.4f} at {chosen}")
        worst = min(worst, kept / old)
    return (chosen if worst >= MIN_KEEP else None), text


def confirmation_table(jobs: int) -> list[Row]:
    table = []
    keys = ("method", "options", "role", "class")
    for key, rows in grouped(measure(PROTOCOL["confirmation"], jobs, False), *keys):
        scored, old, new = (sum(r[k] for r in rows) for k in ("scored", "old", "new"))
        good, kept = (sum(r[k] for r in rows) for k in ("accurate_old", "accurate_new"))
        reject = key[2] == "reject"
        value = new / scored if reject else kept / good
        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "records": len(rows),
                "coverage_in_band": old / scored,
                "coverage_new": new / scored,
                "retained": new / old if old else None,
                "statistic": value,
                "limit": MAX_REJECT if reject else MIN_KEEP,
                "passed": value <= MAX_REJECT if reject else value >= MIN_KEEP,
            },
        )
    return table


def gap_table() -> list[Row]:
    """Criterion C3 on 16 gap positions, filled with zeros or NaN."""
    spec = PROTOCOL["confirmation"]["gaps"]
    clean = tone(59.3, spec["samples"], 0.7)
    table = []
    for method, config in CONFIGURATIONS:
        support = support_length(method, config)
        whole, _ = stream(build(method, config, NEW), clean)
        for fill in spec["fills"]:
            early, returns, worst, silent = 0, [], 0.0, 0
            for k in range(16):
                start = 6011 + 89 * k
                stop = start + spec["length"]
                voltage = clean.copy()
                voltage[start:stop] = 0.0 if fill == "zero" else np.nan
                hz, valid = stream(build(method, config, NEW), voltage)
                early += int(np.sum(valid[stop : stop + support - 1]))
                after = np.flatnonzero(valid[stop:])
                silent += after.size == 0
                if after.size:
                    returns.append(int(after[0]))
                    difference = np.abs(hz - whole)[stop:][after]
                    worst = max(worst, float(difference.max()))
            exact = fill != "zero" or worst <= GAP_TOLERANCE_HZ
            table.append(
                {
                    "method": method,
                    "options": describe(config),
                    "fill": fill,
                    "support": support,
                    "valid_before_refill": early,
                    "min_return": min(returns, default=None),
                    "max_return": max(returns, default=None),
                    "gaps_without_return": silent,
                    "max_difference_hz": f"{worst:.3g}" if returns else None,
                    "passed": early == 0 and exact,
                },
            )
    return table


def write(path: Path, rows: list[Row]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream_:
        writer = csv.DictWriter(stream_, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(formatted(row) for row in rows)


def calibrate(folder: Path, jobs: int) -> None:
    table = calibration_table(measure(PROTOCOL["calibration"], jobs, True))
    write(folder / "energia-312-calibracion.csv", table)
    chosen, text = select(table)
    print("\n".join(text))
    print(f"selected threshold: {chosen}")


def first_attempt(folder: Path, jobs: int) -> None:
    rows = measure(FIRST["calibration"], jobs, True)
    table = calibration_table(rows)
    write(folder / "energia-312-calibracion-v1.csv", table)
    chosen, text = select(table, first=True)
    print("\n".join(text))
    print(f"selected threshold: {chosen}")
    keep = [r for r in rows if r["role"] == "keep"]
    for key, group in grouped(keep, "method", "options"):
        ratio, error = (
            np.concatenate([r[k] for r in group]) for k in ("ratios", "errors")
        )
        low = error[ratio < 0.2]
        if low.size:
            print(
                f"{' '.join(key)}: {low.size} samples below 0.2, "
                f"error {low.min():.2f} to {low.max():.2f} Hz",
            )


def confirm(folder: Path, jobs: int) -> None:
    table, gaps = confirmation_table(jobs), gap_table()
    write(folder / "energia-312-confirmacion.csv", table)
    write(folder / "energia-312-huecos.csv", gaps)
    parts = {
        "C1_reject": [r for r in table if r["role"] == "reject"],
        "C2_keep": [r for r in table if r["role"] == "keep"],
        "C3_refill": gaps,
    }
    for name, rows in parts.items():
        missed = [r for r in rows if not r["passed"]]
        print(f"{name}: {len(rows) - len(missed)} of {len(rows)} cells pass")
        for row in missed:
            print("  missed", formatted(row))


def main() -> None:
    commands: dict[str, Callable[[Path, int], None]] = {
        "calibrate": calibrate,
        "first": first_attempt,
        "confirm": confirm,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=commands)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    commands[args.command](args.folder, args.jobs)


if __name__ == "__main__":
    main()
