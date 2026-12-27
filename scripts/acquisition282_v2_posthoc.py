"""Post-hoc analyses around acquisition-282-v2. Nothing here was registered.

1. Cause of the v1 baseline outlier, confirmation block 6. The registered v2
   interventions are applied to that record, plus three checks.
2. A second cause for the v2 crossing outliers that the registered candidate leaves
   unknown, tested against a displaced burst.
3. Blocks behind the inconclusive H3.

Frozen v1 files and the registered v2 tables are read and never rewritten.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scripts.acquisition282 import EVENT, FS, N, labels, rising, waveform
from scripts.acquisition282_report import load_protocol as load_v1
from scripts.acquisition282_v2 import (
    DOCS,
    EVIDENCE as REGISTERED,
    SIGNAL,
    V1_SUPPLEMENT,
    Array,
    arm,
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

from openfreqbench.io.trace_store import new_directory, write_json

EVIDENCE = DOCS / "evidencia/acquisition282-v2-posterior"
BLOCK, NOMINAL = 6, 60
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


def check(folder: Path = EVIDENCE, rows: int | None = None) -> None:
    """Recompute the analyses, or the first outlier ``rows``, and compare them."""
    for name, table in (("outliers", outlier_table(rows)), ("h3", h3_blocks())):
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
    args = parser.parse_args()
    if args.check:
        check()
        print("The stored post-hoc analyses are reproduced")
        return
    result = analyse()
    with new_directory(args.output) as stage:
        write_json(stage / "block6.json", result)
        write_csv(outlier_table(), stage / "outliers.csv")
        write_csv(h3_blocks(), stage / "h3.csv")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
