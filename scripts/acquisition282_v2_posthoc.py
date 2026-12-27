"""Post-hoc analyses around acquisition-282-v2. Nothing here was registered.

1. Cause of the v1 baseline outlier, confirmation block 6. The registered v2
   interventions are applied to that record, plus three checks.
2. A second cause for the v2 crossing outliers that the registered candidate leaves
   unknown, tested against a displaced burst.
3. Blocks behind the inconclusive H3.
4. Detections that move by a sample, a second source of large crossing changes.
5. Fixed against geometric burst lengths, for the size of H6.
6. Spread of the block ratios of H4, H5 and H7, outlier counts and the hash of the
   uncompressed summary.

Frozen v1 files and the registered v2 tables are read and never rewritten.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scripts.acquisition282 import (
    EVENT,
    FS,
    Acquisition,
    Mask,
    N,
    hann3c,
    labels,
    repair,
    rising,
    waveform,
)
from scripts.acquisition282_report import load_protocol as load_v1
from scripts.acquisition282_supplement import event_shift
from scripts.acquisition282_v2 import (
    DOCS,
    EVIDENCE as REGISTERED,
    SIGNAL,
    V1_SUPPLEMENT,
    Array,
    Condition,
    acquire,
    arm,
    burst_mask,
    condition,
    crossing_rmse,
    detections,
    event_fraction,
    load_protocol,
    noise_of,
    outlier_tests,
    shifted_reference,
    shifted_waveform,
    write_csv,
)
from scripts.noise225 import noise_record, phase_draw
from scripts.noise225_report import WINDOWS

from openfreqbench.io.trace_store import new_directory, write_json

EVIDENCE = DOCS / "evidencia/acquisition282-v2-posterior"
BLOCK, NOMINAL = 6, 60
NEW_SEED, NEW_BLOCKS = 344300, 300
PHASES = 360


def published() -> tuple[float, float]:
    """Baseline RMSE of the block and median of its cell, as printed by v1."""
    table = pd.read_csv(V1_SUPPLEMENT / "spread.csv")
    row = table[
        (table.nominal_hz == NOMINAL)
        & (table.severity == "ramp")
        & (table.noise == "clustered")
        & (table.condition == "drift_100ppm")
        & (table.method == "crossing")
    ].iloc[0]
    if row.rmse_baseline_max_block != BLOCK:
        raise ValueError("Block 6 is not the published outlier")
    return float(row.rmse_baseline_max), float(row.rmse_baseline_median)


def analyse() -> dict[str, object]:
    p = load_v1()
    identity = [p["confirmation_seed"], BLOCK]
    rmse, median = published()
    limit = 10 * median
    tests = outlier_tests("ramp", NOMINAL, "clustered", 40.0, 0.0, identity, limit)
    if not np.isclose(tests["rmse_hz"], rmse, rtol=1e-5):
        raise ValueError("The v1 record was not reproduced")

    phase = phase_draw(identity)
    noise, active = noise_record("clustered", N, identity, snr_db=p["snr_db"])
    clean = waveform("ramp", phase, NOMINAL, labels())
    v = clean + noise
    k = EVENT + round(10 * tests["first_extra_ms"])
    # Every detection of the record whose reading is wrong by more than 5 Hz.
    y = rising(v)[0]
    wrong = [
        dict(ms=(int(i) - EVENT) / 10, hz=float(y[i]))
        for i in detections(v)
        if abs(y[i] - NOMINAL) > 5
    ]
    # Same draws without the burst component, which leaves the background.
    background = np.where(active, 0, noise)
    # A tone whose carrier has the phase of the ramp at the extra crossing.
    lag = 2 * np.pi * ((k - EVENT) / FS) ** 2
    flat = np.full(N, float(NOMINAL))

    def tone(angle: float) -> float:
        return crossing_rmse(waveform("tone", angle, NOMINAL, labels()) + noise, flat)

    sweep = [tone(phase + 2 * np.pi * j / PHASES) for j in range(PHASES)]
    return dict(
        status="post hoc, not registered, v1 files unchanged",
        source="acquisition-282-v1 confirmation, ramp, clustered 40 dB, 60 Hz, crossing",
        block=BLOCK,
        registered_v2_tests=tests,
        burst_active_at_extra=bool(active[k]),
        clean_pu=[float(x) for x in clean[k - 1 : k + 1]],
        noisy_pu=[float(x) for x in v[k - 1 : k + 1]],
        wrong_readings=wrong,
        rmse_burst_samples_noise_free_hz=crossing_rmse(
            clean + background,
            shifted_reference("ramp", NOMINAL, 0.0),
        ),
        ramp_phase_lag_deg=float(np.degrees(lag)),
        rmse_tone_same_phase_at_burst_hz=tone(phase - lag),
        phases=PHASES,
        phases_with_outlier=int(np.sum(np.array(sweep) > limit)),
    )


def irregular(expected: Array, found: Array, near: int) -> Array:
    """Samples around which detections and true crossings do not match one to one."""
    apart = np.abs(expected[:, None] - found[None, :]) <= near
    lone = found[~apart.any(axis=0)]
    several = expected[apart.sum(axis=1) > 1]
    missed = expected[apart.sum(axis=1) == 0]
    return np.unique(np.r_[lone, several, missed]).astype(int)


def around(centres: Array, near: int) -> Array:
    flags = np.zeros(N, dtype=bool)
    for k in centres:
        flags[max(k - near, 0) : k + near + 1] = True
    return flags


def repeated_detection(row: pd.Series, seed: int) -> dict[str, object]:
    """Silence the noise around irregular detections, or half a cycle later."""
    f = int(row.nominal_hz)
    identity = [seed, int(row.block)]
    fraction = event_fraction(row.position, identity)
    clean = shifted_waveform(row.severity, phase_draw(identity), f, labels(), fraction)
    reference = shifted_reference(row.severity, f, fraction)
    noise = noise_of(row.noise, row.snr_db, identity)
    near = 2 * FS // 1000
    expected, found = detections(clean), detections(clean + noise)
    centres = irregular(expected, found, near)
    # Twice the matching distance, so that a silenced edge covers the whole pair.
    local = around(centres, 2 * near)
    half = round(FS / f / 2)
    elsewhere = np.r_[np.zeros(half, dtype=bool), local[:-half]]
    apart = np.abs(expected[:, None] - found[None, :]) <= near
    inside = found[(found >= EVENT) & (found > found[0])]
    out = dict(
        repeated=int(np.maximum(apart.sum(axis=1) - 1, 0).sum()),
        lone=int((~apart.any(axis=0)).sum()),
        missed=int((~apart.any(axis=1)).sum()),
        max_reading_hz=float(np.max(rising(clean + noise)[0][inside])),
        rmse_silenced_hz=crossing_rmse(clean + np.where(local, 0, noise), reference),
        rmse_silenced_later_hz=crossing_rmse(
            clean + np.where(elsewhere, 0, noise),
            reference,
        ),
    )
    explained = out["rmse_silenced_hz"] <= row.limit_hz < out["rmse_silenced_later_hz"]
    return out | dict(explained=bool(explained))


def outlier_table(rows: int | None = None) -> pd.DataFrame:
    seed = load_protocol()["confirmation_seed"]
    table = pd.read_csv(REGISTERED / "outliers.csv").head(rows)
    keep = [*SIGNAL, "block", "rmse_baseline", "limit_hz", "verdict"]
    found = pd.DataFrame([repeated_detection(r, seed) for _, r in table.iterrows()])
    return table[keep].rename(columns={"verdict": "registered_verdict"}).join(found)


def h3_blocks() -> pd.DataFrame:
    """H3 again after dropping its largest on-grid blocks one at a time."""
    blocks = pd.read_csv(REGISTERED / "blocks.csv.gz")
    h = load_protocol()["headline"]["hypotheses"]["H3"]
    a, b = (
        arm(blocks, h["method"], h[side]).set_index("block").change_rms
        for side in ("numerator", "denominator")
    )
    order = b.sort_values(ascending=False).index
    rows = []
    for dropped in range(5):
        keep = order[dropped:]
        rows.append(
            dict(
                dropped=dropped,
                next_block=int(order[dropped]),
                next_grid_hz=b[order[dropped]],
                next_mid_hz=a[order[dropped]],
                mid_mean_hz=a[keep].mean(),
                grid_mean_hz=b[keep].mean(),
                ratio=a[keep].mean() / b[keep].mean(),
                blocks_lower_off_grid=int((a[keep] < b[keep]).sum()),
            ),
        )
    return pd.DataFrame(rows)


def roots(v: Array, found: Array) -> Array:
    """Interpolated crossing before each detection, in samples."""
    a, b = v[found - 1], v[found]
    return np.asarray(found - 1 - a / (b - a))


def moved_detections() -> pd.DataFrame:
    """Crossing changes at 1 us, with and without the samples of moved detections.

    ``excluded_hz`` drops the samples between the old and the new index of every
    detection that moved. ``root_shift_us`` is the largest displacement of an
    interpolated crossing, from the last one before the event on. A value far above
    the jitter means that another zero crossing was taken. ``relocated_hz`` puts an early event sample after the jump.
    """
    p = load_protocol()
    span = slice(*WINDOWS["primary"])
    spec = condition(p, "jitter_1us")
    rows = []
    for f in p["nominal_hz"]:
        for position in p["event_positions"]:
            for block in range(p["blocks"]):
                identity = [p["confirmation_seed"], block]
                fraction = event_fraction(position, identity)
                noise = noise_of("gaussian", 40.0, identity)
                phase = phase_draw(identity)

                def record(
                    chain: Condition,
                    added: Array | float = 0.0,
                    f: int = f,
                    phase: float = phase,
                    noise: Array = noise,
                    fraction: float = fraction,
                    identity: list[int] = identity,
                ) -> tuple[Array, int, Array]:
                    args = ("composite", phase, f, noise + added)
                    r = acquire(*args, chain, fraction, identity)
                    return r.voltage, r.side_changes, r.offset_s

                v0, _, _ = record(Condition(Acquisition()))
                v, sides, offset = record(spec)
                y0, y = rising(v0)[0], rising(v)[0]
                d0, d = detections(v0), detections(v)
                moved = np.zeros(N, dtype=bool)
                shift = np.nan
                same_count = len(d0) == len(d)
                if same_count:
                    for a, b in zip(d0, d, strict=True):
                        moved[min(a, b) : max(a, b)] = True
                    near = d0 >= d0[d0 < EVENT][-1]
                    gap = roots(v, d)[near] - roots(v0, d0)[near]
                    shift = 1e6 / FS * np.abs(gap).max()
                change = (y - y0)[span]
                kept = change[~moved[span]]
                row = dict(
                    nominal_hz=f,
                    position=position,
                    block=block,
                    side_changes=sides,
                    same_count=same_count,
                    moved_samples=int(moved[span].sum()),
                    root_shift_us=shift,
                    change_hz=np.sqrt(np.mean(change**2)),
                    excluded_hz=np.sqrt(np.sum(kept**2) / len(change)),
                    relocated_hz=np.nan,
                )
                if position == "grid":
                    w = record(spec, event_shift(phase, f, offset))[0]
                    late = (rising(w)[0] - y0)[span]
                    row["relocated_hz"] = np.sqrt(np.mean(late**2))
                rows.append(row)
    return pd.DataFrame(rows)


def fixed_burst_mask(loss_prob: float, length: int, identity: list[int]) -> Mask:
    """Bursts of constant length after geometric gaps, same expected loss."""
    enter = loss_prob / (length * (1 - loss_prob))
    u = np.random.default_rng([*identity, 4]).random(N)
    lost = np.zeros(N, dtype=bool)
    # Stationary start: inside a burst with probability loss_prob, at any phase of it.
    k = 0
    if u[0] < loss_prob:
        k = 1 + int(u[0] / loss_prob * length)
        lost[:k] = True
    while k < N:
        if u[k] < enter:
            lost[k : k + length] = True
            k += length
        else:
            k += 1
    return ~lost


def burst_lengths() -> pd.DataFrame:
    """H6 cell with fixed and geometric bursts, registered and new blocks."""
    p = load_protocol()
    masks = {
        "geometric": lambda i: burst_mask(0.01, 10, i),
        "fixed": lambda i: fixed_burst_mask(0.01, 10, i),
    }
    alone = condition(p, "loss_1pct_hold")
    span = slice(*WINDOWS["primary"])
    rows = []
    for seed, blocks in ((p["confirmation_seed"], p["blocks"]), (NEW_SEED, NEW_BLOCKS)):
        values: dict[str, list[float]] = {k: [] for k in ("independent", *masks)}
        lost: dict[str, list[float]] = {k: [] for k in values}
        for block in range(blocks):
            identity = [seed, block]
            noise = noise_of("gaussian", 40.0, identity)
            args = ("composite", phase_draw(identity), NOMINAL, noise)
            v0 = acquire(*args, Condition(Acquisition()), 0.5, identity).voltage
            y0 = hann3c(v0, NOMINAL)[0]
            seen = {k: mask(identity) for k, mask in masks.items()}
            seen["independent"] = acquire(*args, alone, 0.5, identity).observed
            for k, observed in seen.items():
                v = repair(np.where(observed, v0, np.nan), "hold", 10)
                change = (hann3c(v, NOMINAL)[0] - y0)[span]
                values[k].append(float(np.sqrt(np.mean(change**2))))
                lost[k].append(1 - observed.mean())
        base = np.array(values["independent"])
        draws = np.random.default_rng(NEW_SEED).integers(0, blocks, (10000, blocks))
        for k in masks:
            x = np.array(values[k])
            ratios = x[draws].mean(axis=1) / base[draws].mean(axis=1)
            lo, hi = np.percentile(ratios, [2.5, 97.5])
            rows.append(
                dict(
                    seed=seed,
                    blocks=blocks,
                    lengths=k,
                    lost_fraction=np.mean(lost[k]),
                    mean_hz=x.mean(),
                    median_hz=np.median(x),
                    max_hz=x.max(),
                    independent_mean_hz=base.mean(),
                    ratio=x.mean() / base.mean(),
                    ratio_lo=lo,
                    ratio_hi=hi,
                ),
            )
    return pd.DataFrame(rows)


def block_ratios() -> pd.DataFrame:
    """Smallest and largest ratio over blocks of each registered hypothesis."""
    blocks = pd.read_csv(REGISTERED / "blocks.csv.gz")
    rows = []
    for name, h in load_protocol()["headline"]["hypotheses"].items():
        a, b = (
            arm(blocks, h["method"], h[side]).change_rms.to_numpy()
            for side in ("numerator", "denominator")
        )
        r = a / b
        rows.append(
            dict(hypothesis=name, min=r.min(), median=np.median(r), max=r.max()),
        )
    return pd.DataFrame(rows)


def outlier_counts(table: pd.DataFrame) -> dict[str, object]:
    left = table[~table.explained]
    return dict(
        rows=len(table),
        distinct_blocks=int(table.block.nunique()),
        unexplained_30db_rows=int((left.snr_db == 30).sum()),
        unexplained_30db_blocks=sorted(set(left[left.snr_db == 30].block.tolist())),
        unexplained_40db_blocks=sorted(set(left[left.snr_db == 40].block.tolist())),
    )


def summary_hash(path: Path) -> dict[str, str]:
    """Hash of the full summary with and without compression."""
    raw = path.read_bytes()
    recorded = json.loads((REGISTERED / "manifest.json").read_text(encoding="utf8"))
    packed = hashlib.sha256(raw).hexdigest()
    if packed != recorded["summary.csv.gz"]:
        raise ValueError("Not the summary of the registered run")
    plain = hashlib.sha256(gzip.decompress(raw)).hexdigest()
    return {"summary.csv.gz": packed, "summary.csv": plain}


def check(folder: Path = EVIDENCE, rows: int | None = None) -> None:
    """Recompute the analyses, or the first outlier ``rows``, and compare them."""
    tables = [("outliers", outlier_table(rows)), ("h3", h3_blocks())]
    tables.append(("block_ratios", block_ratios()))
    if rows is None:
        tables.append(("moved_detections", moved_detections()))
        tables.append(("burst_lengths", burst_lengths()))
    for name, table in tables:
        kept = pd.read_csv(folder / f"{name}.csv").head(len(table))
        pd.testing.assert_frame_equal(table, kept, rtol=1e-5, check_dtype=False)
    stored = json.loads((folder / "block6.json").read_text(encoding="utf8"))
    found = json.loads(json.dumps(analyse()))

    def compare(a: object, b: object) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            if a.keys() != b.keys():
                raise ValueError("Different fields")
            for key in a:
                compare(a[key], b[key])
        elif isinstance(a, list) and isinstance(b, list):
            for x, y in zip(a, b, strict=True):
                compare(x, y)
        elif isinstance(a, float) and isinstance(b, float):
            np.testing.assert_allclose(a, b, rtol=1e-6)
        elif a != b:
            raise ValueError(f"{a!r} differs from {b!r}")

    compare(found, stored)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--output", type=Path)
    parser.add_argument("--summary", type=Path, help="summary.csv.gz of the full run")
    args = parser.parse_args()
    if args.check:
        check()
        print("The stored post-hoc analyses are reproduced")
        return
    if args.summary is None:
        parser.error("--output needs --summary")
    result = analyse()
    with new_directory(args.output) as stage:
        write_json(stage / "block6.json", result)
        outliers = outlier_table()
        write_csv(outliers, stage / "outliers.csv")
        write_json(stage / "outlier_counts.json", outlier_counts(outliers))
        write_json(stage / "summary_hash.json", summary_hash(args.summary))
        write_csv(moved_detections(), stage / "moved_detections.csv")
        write_csv(burst_lengths(), stage / "burst_lengths.csv")
        write_csv(block_ratios(), stage / "block_ratios.csv")
        write_csv(h3_blocks(), stage / "h3.csv")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
