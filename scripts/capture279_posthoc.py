"""Post-hoc sweeps on the draws of capture279-v1. Not registered.

Requested by the review of the confirmation, after its results were known. They
look for causes and validate no correction. The filter is a batched copy of the
shipped UKF equations with a configurable lower frequency limit. The package is
not modified and the registered tables are only read.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import math
from pathlib import Path
import sys
from typing import Any, NamedTuple

import numpy as np
from scripts import capture279 as study

FLOOR_HZ = 20.0
Row = study.Row


class Records(NamedTuple):
    """The 720 registered draws, one per column."""

    phase: Any
    peak: Any
    normals: Any
    stratum: Any


def records() -> Records:
    draws = [
        study.draw(study.CONFIRMATION, s, b)
        for s in range(study.STRATA)
        for b in range(study.BLOCKS)
    ]
    return Records(
        np.array([d.phase for d in draws]),
        np.array([d.peak for d in draws]),
        np.array([d.normals for d in draws]).T,
        np.repeat(np.arange(study.STRATA), study.BLOCKS),
    )


def tones(r: Records, hz: float, fs: float = study.FS) -> Any:
    """The snr40 records, optionally at another sampling rate."""
    n = np.arange(study.N)[:, None]
    clean = r.peak * np.sin(r.phase + 2 * np.pi * hz * n / fs)
    return clean + r.peak / (100 * math.sqrt(2)) * r.normals


def rms_peak(v: Any, length: int, first: Any = 1.0) -> Any:
    """RMS peak of the previous cycle, with a chosen value during the first one."""
    energy = np.vstack([np.zeros(v.shape[1]), np.cumsum(v[:-1] ** 2, axis=0)])
    out = np.ones(v.shape) * first
    out[length:] = np.sqrt(
        np.maximum(1e-6, 2 * (energy[length:] - energy[:-length]) / length),
    )
    return out


def batch_ukf(
    v: Any,
    amplitude: Any,
    start_hz: float,
    *,
    floor_hz: float = FLOOR_HZ,
    ceiling_hz: float = 160.0,
    start_phase: Any = 0.0,
    q: float = 0.25,
    r: float = 0.01,
    fs: float = study.FS,
    omega_variance: float = 10.0,
) -> Any:
    """Internal frequency of the UKF, samples by records."""
    period, alpha = 1 / fs, 1e-3
    spread = 2 * alpha**2
    side = 1 / (2 * spread)
    mean_w = np.array([1 - 4 * side, side, side, side, side])[:, None]
    cov_w = mean_w.copy()
    cov_w[0] += 3 - alpha**2
    count = v.shape[1]
    phase = np.broadcast_to(np.asarray(start_phase, dtype=float), (count,)).copy()
    omega = np.full(count, 2 * np.pi * start_hz)
    p00, p01, p11 = (
        np.full(count, 10.0),
        np.zeros(count),
        np.full(count, omega_variance),
    )
    zero = np.zeros(count)
    out = np.empty(v.shape)
    for n, (sample, peak) in enumerate(zip(v, amplitude, strict=True)):
        l00 = np.sqrt(spread * p00)
        l10 = spread * p01 / l00
        l11 = np.sqrt(spread * p11 - l10**2)
        # Offsets from the mean. They keep the digits that the huge weights would cancel.
        dw = np.array([zero, l10, l11, -l10, -l11])
        dp = np.array([zero, l00, zero, -l00, zero]) + period * dw
        centre = phase + period * omega
        dz = peak * (
            np.cos(centre) * np.sin(dp) - 2 * np.sin(centre) * np.sin(dp / 2) ** 2
        )
        shift = (mean_w * dz).sum(axis=0)
        dz -= shift
        s = (cov_w * dz**2).sum(axis=0) + r
        k0, k1 = (cov_w * dp * dz).sum(axis=0) / s, (cov_w * dw * dz).sum(axis=0) / s
        innovation = sample - peak * np.sin(centre) - shift
        phase = (centre + k0 * innovation) % (2 * np.pi)
        omega = np.clip(
            omega + k1 * innovation,
            2 * np.pi * floor_hz,
            2 * np.pi * ceiling_hz,
        )
        p00 = (cov_w * dp**2).sum(axis=0) - k0**2 * s
        p01 = (cov_w * dp * dw).sum(axis=0) - k0 * k1 * s
        p11 = (cov_w * dw**2).sum(axis=0) + q**2 - k1**2 * s
        out[n] = omega / (2 * np.pi)
    return out


def captured(hz: Any, truth: Any, first: int = 2_000) -> Any:
    x = hz[first:]
    return ((x >= 40) & (x <= 80) & (np.abs(x - truth) <= study.CAPTURE_HZ)).all(axis=0)


def simulate(
    r: Records,
    nominal: int,
    start: float,
    *,
    fs: float = study.FS,
    first_peak: Any = 1.0,
    **options: Any,
) -> Any:
    v = tones(r, nominal - 0.5, fs)
    peak = rms_peak(v, round(fs / nominal), first_peak)
    return batch_ukf(v, peak, start, fs=fs, **options)


def describe(
    r: Records,
    nominal: int,
    start: float,
    base: Any = None,
    **options: Any,
) -> Row:
    """Losses of one setting. `base` holds the captures of the shipped setting."""
    fs, floor = options.get("fs", study.FS), options.get("floor_hz", FLOOR_HZ)
    hz = simulate(r, nominal, start, **options)
    kept = captured(hz, nominal - 0.5, round(0.2 * fs))
    touched = (hz <= floor + 1e-6).any(axis=0)
    tail = np.median(hz[study.TAIL], axis=0)[~kept]
    by_stratum = np.bincount(r.stratum[~kept], minlength=study.STRATA)
    return {
        "post_hoc_nominal": nominal,
        "post_hoc_start_hz": start,
        "post_hoc_floor_hz": floor,
        "post_hoc_fs_hz": fs,
        "post_hoc_records": len(kept),
        "post_hoc_lost": int((~kept).sum()),
        "post_hoc_newly_lost": None if base is None else int((base & ~kept).sum()),
        "post_hoc_recovered": None if base is None else int((kept & ~base).sum()),
        "post_hoc_reached_floor": int(touched.sum()),
        "post_hoc_reached_floor_and_captured": int((touched & kept).sum()),
        "post_hoc_lost_tail_min_hz": float(tail.min()) if len(tail) else None,
        "post_hoc_lost_tail_max_hz": float(tail.max()) if len(tail) else None,
        "post_hoc_lost_by_stratum": " ".join(map(str, by_stratum)),
    }


def floor_sweep(r: Records) -> list[Row]:
    cases = [
        (60, 60.0, (10.0, 20.0, 21.0, 22.0, 23.0, 24.0, 25.0, 30.0)),
        (60, 50.0, (20.0, 23.0, 24.0, 25.0)),
        (50, 50.0, (10.0, 16.0, 50 / 3, 18.0, 19.0, 20.0)),
        (50, 60.0, (10.0, 16.0, 50 / 3, 18.0, 19.0, 20.0)),
    ]
    return [
        describe(r, nominal, start, floor_hz=floor)
        for nominal, start, floors in cases
        for floor in floors
    ]


def start_sweep(r: Records) -> list[Row]:
    offsets = (-20.0, -15.0, -10.0, -5.0, 0.0, 0.5, 5.0, 10.0, 15.0, 20.0)
    return [
        describe(r, nominal, nominal - 0.5 + offset)
        for nominal in study.NOMINALS
        for offset in offsets
    ]


def sampling_sweep(r: Records) -> list[Row]:
    """Equal samples per cycle, then also q, P0 and both limits scaled by 1.2."""
    k = 1.2
    up: Row = {"q": 0.25 * k, "omega_variance": 10 * k**2}
    down: Row = {"q": 0.25 / k, "omega_variance": 10 / k**2}
    up |= {"floor_hz": FLOOR_HZ * k, "ceiling_hz": 160 * k}
    down |= {"floor_hz": FLOOR_HZ / k, "ceiling_hz": 160 / k}
    slow, fast = 25_000 / 3, 12_000.0
    cases: tuple[tuple[int, str, Row], ...] = (
        (60, "shipped", {}),
        (60, "sampling", {"fs": fast}),
        (60, "sampling, q, P0 and limits", {"fs": fast, **up}),
        (50, "shipped", {}),
        (50, "sampling", {"fs": slow}),
        (50, "sampling, q, P0 and limits", {"fs": slow, **down}),
    )
    return [
        {"post_hoc_scaled": name, **describe(r, nominal, float(nominal), **options)}
        for nominal, name, options in cases
    ]


def intervention_sweep(r: Records) -> list[Row]:
    """The registered interventions on all 720 records, not only on the lost ones."""
    out = []
    for start in (60.0, 50.0):
        base = captured(simulate(r, 60, start), 59.5)
        truth, state_phase = 59.5, r.phase - 2 * np.pi * 59.5 / study.FS
        cases: tuple[tuple[str, float, Row], ...] = (
            ("none", start, {}),
            (
                "true_phase",
                start,
                {"start_phase": r.phase - 2 * np.pi * start / study.FS},
            ),
            ("true_frequency", truth, {}),
            ("true_state", truth, {"start_phase": state_phase}),
            ("true_first_cycle_peak", start, {"first_peak": r.peak}),
        )
        for name, initial, options in cases:
            row = describe(r, 60, initial, base, **options)
            out.append({"post_hoc_arm_start_hz": start, "post_hoc_change": name, **row})
    return out


def lost_draws(r: Records) -> list[Row]:
    """Initial phase and peak of the records of stratum 9, where every matched loss lies."""
    kept = captured(simulate(r, 60, 60.0), 59.5)
    return [
        {
            "post_hoc_block": int(i % study.BLOCKS),
            "post_hoc_phase_rad": float(r.phase[i]),
            "post_hoc_peak_pu": float(r.peak[i]),
            "post_hoc_assumed_peak_excess": float(1 / r.peak[i] - 1),
            "post_hoc_captured": int(kept[i]),
        }
        for i in np.flatnonzero(r.stratum == 9)
    ]


def archived(floors: tuple[float, ...] = (20.0, 24.0)) -> list[Row]:
    """The twelve losses of #212 with two lower limits."""
    out = []
    for row in study.known_rows():
        nominal, slope, seed = (int(row[k]) for k in ("nominal", "slope", "seed"))
        v, reference, _ = study.inputs212(nominal, slope, row["noise"], seed)
        peak = study.rms_amplitude(v, nominal)[:, None]
        for floor in floors:
            hz = batch_ukf(v[:, None], peak, 60.0, floor_hz=floor)
            hit = captured(hz, reference[study.SCORE][:, None])
            out.append(
                {
                    **{f"post_hoc_{k}": row[k] for k in ("slope", "noise", "seed")},
                    "post_hoc_floor_hz": floor,
                    "post_hoc_captured": int(hit[0]),
                },
            )
    return out


def agreement(r: Records, folder: Path = study.EVIDENCE) -> int:
    """Records whose capture differs from the registered run of the shipped filter."""
    stored = {
        (row["nominal"], row["start"], row["stratum"], row["block"]): row["captured"]
        == "1"
        for row in study.read_csv(folder / "trials.csv.gz")
        if (row["method"], row["arm"], row["noise"]) == ("UKF", "tuned_rms", "snr40")
    }
    different = 0
    for nominal in study.NOMINALS:
        for start in study.STARTS:
            hz = simulate(r, nominal, study.start_hz(nominal, start))
            for i, hit in enumerate(captured(hz, nominal - 0.5)):
                stratum, block = divmod(i, study.BLOCKS)
                key = (str(nominal), start, str(stratum), str(block))
                different += int(stored[key] != hit)
    return different


SWEEPS: dict[str, Callable[[Records], list[Row]]] = {
    "posthoc-floor.csv": floor_sweep,
    "posthoc-start.csv": start_sweep,
    "posthoc-sampling.csv": sampling_sweep,
    "posthoc-interventions.csv": intervention_sweep,
    "posthoc-stratum9.csv": lost_draws,
    "posthoc-archived.csv": lambda _: archived(),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=study.EVIDENCE)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    args = parser.parse_args()
    r = records()
    different = agreement(r)
    print(f"{different} of 2880 captures differ from the registered run")
    problems = different
    for name, sweep in SWEEPS.items():
        rows = sweep(r)
        if args.check:
            found = study.differences(study.read_csv(args.output / name), rows, 1e-4)
            problems += len(found)
            print(name, found or "matches")
        else:
            study.write_csv(args.output / name, rows)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
