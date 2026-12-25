"""Run, verify and plot the three-phase study sequence-226-v1.

    python -m scripts.sequence226_report run --split confirmation --output DIR
    python -m scripts.sequence226_report publish --run DIR
    python -m scripts.sequence226_report --check
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
from typing import Any

import numpy as np
import pandas as pd
from scripts import sequence226 as seq
from scripts.acquisition282 import hann3c
from scripts.acquisition282_report import score, summarize
from scripts.noise225_report import digest

from openfreqbench.experimental.sequence_frontend import (
    PositiveSequenceFrontEnd,
    clarke,
)
from openfreqbench.experimental.sequence_signals import SequenceEvent
from openfreqbench.io.trace_store import file_hash, new_directory, write_json

EVIDENCE = seq.PROTOCOL.parents[1] / "evidencia/sequence226"
# Added after the confirmation. The registered tables stay in EVIDENCE.
SUPPLEMENT = EVIDENCE.with_name("sequence226-suplemento")
FAULT = slice(3000, 6000)
RATIOS = ("ratio_0.1", "ratio_0.3", "ratio_0.6", "ratio_0.9")
KEY = ["nominal_hz", "carrier", "case", "method", "window"]
SAMPLE_BLOCKS = 2
Row = dict[str, Any]
Trace = tuple[np.ndarray, np.ndarray]


def compare(p: Row, a: Trace, b: Trace, ref: np.ndarray, window: str) -> Row:
    """Score two traces on shared instants and add their largest errors."""
    lo, hi = p["windows_samples"][window]
    gated = seq.gate_reference(ref, (lo, hi))
    row = score(a, b, gated, (lo, hi), p["statistics"]["min_support"])
    shared = a[1][lo:hi] & b[1][lo:hi]
    row["available_baseline"] = int(b[1][lo:hi].sum())
    for name, trace in (("peak", a), ("peak_baseline", b)):
        error = np.abs(trace[0][lo:hi] - gated[lo:hi])[shared]
        row[name] = float(error.max()) if row["eligible"] else math.nan
    defined = np.isfinite(ref[lo:hi]).all()
    row["reason"] = "" if row["eligible"] else "support" if defined else "reference"
    return row


def trial(p: Row, seed: int, block: int) -> tuple[list[Row], ...]:
    """Score one block. All records share its phase and noise."""
    angle = seq.clearing_angle(seed, block)
    noise = seq.channel_noise(p, seed, block)
    scores: list[Row] = []
    inputs: list[Row] = []
    undefined: list[Row] = []
    failures: list[Row] = []
    for nominal in p["nominal_hz"]:
        for carrier in p["carriers"]:
            zero: dict[tuple[str, str], Trace] = {}
            for case, raw in p["cases"].items():
                base = dict(block=block, nominal_hz=nominal, carrier=carrier, case=case)
                record = seq.clean_record(p, seq.event(raw), nominal, carrier, angle)
                ref = record.reference_hz
                x = record.abc + noise
                found, failed = seq.tracks(p, x, nominal)
                failures += [base | row for row in failed]
                inputs.append(
                    base
                    | dict(
                        input_sha256=digest(x),
                        reference_sha256=digest(ref),
                        undefined=int(np.isnan(ref).sum()),
                    ),
                )
                pairs = [
                    ((m, t), (m, "phase_a" if m != "hann3c_sv" else "abc"))
                    for m, t in found
                    if t == "front_end"
                ]
                if case == "ratio_0":
                    zero = found
                for window in p["windows_samples"]:
                    for a, b in pairs:
                        kind = seq.contrast_kind(a, b)
                        scores.append(
                            base
                            | dict(contrast=kind, method=a[0], window=window)
                            | compare(p, found[a], found[b], ref, window),
                        )
                    if case in RATIOS:
                        for key, trace in found.items():
                            scores.append(
                                base
                                | dict(
                                    contrast="ratio",
                                    method="@".join(key),
                                    window=window,
                                )
                                | compare(p, trace, zero[key], ref, window),
                            )
                gone = np.isnan(ref)
                if gone.any():
                    undefined += [
                        base
                        | dict(
                            method=m,
                            track=t,
                            reported=float(valid[gone].mean()),
                        )
                        for (m, t), (_, valid) in found.items()
                    ]
    return scores, inputs, undefined, failures


def effects(trials: pd.DataFrame, p: Row, blocks: int) -> pd.DataFrame:
    """Paired block bootstrap of every contrast, with the 282 helper."""
    q = dict(
        bootstrap_seed=p["statistics"]["bootstrap_seed"],
        bootstrap_reps=p["statistics"]["bootstrap_reps"],
    )
    names = {"carrier": "severity", "case": "condition"}
    parts = []
    for kind, frame in trials.groupby("contrast", sort=False):
        table = summarize(frame.rename(columns=names).assign(noise="g"), q, blocks)
        table = table.rename(columns={v: k for k, v in names.items()})
        reason = frame.groupby(KEY, sort=False).reason.max().reset_index()
        table = table.drop(columns="noise").merge(reason, on=KEY, validate="1:1")
        withheld = table.eligible < blocks
        table.loc[withheld & (table.reason == ""), "reason"] = "support"
        parts.append(table.assign(contrast=kind))
    out = pd.concat(parts, ignore_index=True)
    return out[["contrast", *[c for c in out if c != "contrast"]]]


def by_track(trials: pd.DataFrame) -> pd.DataFrame:
    """One row per method, track and block, on the pair's shared support."""
    frame = trials[trials.contrast != "ratio"]
    keep = ["block", *KEY, "eligible"]
    front = frame[[*keep, "rmse", "peak"]].assign(track="front_end")
    other = frame[[*keep, "rmse_baseline", "peak_baseline"]].rename(
        columns={"rmse_baseline": "rmse", "peak_baseline": "peak"},
    )
    names = np.where(other.method == "hann3c_sv", "abc", "phase_a")
    return pd.concat([other.assign(track=names), front], ignore_index=True)


def tails(trials: pd.DataFrame, blocks: int) -> pd.DataFrame:
    """Tail risk of the block RMSE. A cell needs every planned block."""

    def worst(x: pd.Series) -> float:
        return float(np.sort(x)[-3:].mean())

    frame = by_track(trials)
    group = frame.groupby([*KEY, "track"], sort=False)
    table = group.rmse.agg(
        mean="mean",
        median="median",
        p95=lambda x: x.quantile(0.95),
        max="max",
        worst3=worst,
    )
    table["peak"] = group.peak.max()
    table["eligible"] = group.eligible.sum()
    table.loc[table.eligible < blocks, table.columns[:-1]] = np.nan
    return table.reset_index()


def quadrants(trials: pd.DataFrame, blocks: int) -> pd.DataFrame:
    """Median and maximum of the blocks that clear in each quadrant."""
    frame = by_track(trials)
    frame = frame[frame.window.isin(["rec_onset", "rec_early"])]
    frame = frame.assign(quadrant=frame.block % 4)
    group = frame.groupby([*KEY, "track", "quadrant"], sort=False)
    table = group.rmse.agg(median="median", max="max")
    table["eligible"] = group.eligible.sum()
    table.loc[table.eligible < blocks / 4, ["median", "max"]] = np.nan
    return table.reset_index()


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x))))


def controls(p: Row, setting: tuple[int, str]) -> tuple[list[Row], list[Row]]:
    """Noise-free records of one nominal and carrier, once each."""
    nominal, carrier = setting
    c = p["deterministic_controls"]
    angle = math.radians(c["clearing_angle_deg"])
    balanced = SequenceEvent((0, 1, 0))
    plan = [
        (name, seq.event(raw), order, order, 0)
        for name, raw in p["cases"].items()
        for order in p["phase_order"]["control_orders"]
    ]
    plan += [
        ("wrong_order", balanced, "acb", "abc", 0),
        ("negative_only", SequenceEvent((0, 0, 1)), "abc", "abc", 0),
        ("skew_1", balanced, "abc", "abc", 1),
    ]
    rows, content = [], []
    for name, case, wired, declared, skew in plan:
        record = seq.clean_record(p, case, nominal, carrier, angle, wired)
        ref = record.reference_hz.copy()
        x = record.abc.copy()
        if skew:
            x[skew:, 1] = record.abc[:-skew, 1]
        if wired != declared:
            ref[:] = np.nan
        base = dict(
            nominal_hz=nominal,
            carrier=carrier,
            case=name,
            wired=wired,
            declared=declared,
        )
        seen = x[:, [0, 2, 1]] if declared == "acb" else x
        v0, v1, v2, residual = seq.recover(record.theta[FAULT], seen[FAULT])
        front, _ = PositiveSequenceFrontEnd(p["fs"], nominal, declared).run(x)
        content.append(
            base
            | dict(
                v0_pu=abs(v0),
                v1_pu=abs(v1),
                v2_pu=abs(v2),
                rebuilt_residual_pu=residual,
                front_end_rms_pu=rms(np.abs(front[5000:6000])),
                phase_a_departure_hz=(
                    float(
                        np.nanmax(np.abs(record.phase_a_hz - record.reference_hz)),
                    )
                    if np.isfinite(record.reference_hz).any()
                    else math.nan
                ),
                undefined=int(np.isnan(ref).sum()),
            ),
        )
        found, failed = seq.tracks(p, x, nominal, declared)
        if failed:
            raise RuntimeError(f"A control failed: {failed}")
        gone = np.isnan(ref)
        for (method, track), (y, valid) in found.items():
            reported = float(valid[gone].mean()) if gone.any() else math.nan
            for window, (lo, hi) in p["windows_samples"].items():
                gated = seq.gate_reference(ref, (lo, hi))
                row = score(
                    (y, valid),
                    (y, valid),
                    gated,
                    (lo, hi),
                    p["statistics"]["min_support"],
                )
                rows.append(
                    base
                    | dict(
                        method=method,
                        track=track,
                        window=window,
                        rmse=row["rmse"],
                        reported_while_undefined=reported,
                    ),
                )
    return rows, content


def analytic(p: Row) -> list[Row]:
    """Compare the front end with the registered closed forms."""
    rows = []
    fs, tolerance = p["fs"], p["analytic_checks"]["tolerance"]
    balanced = SequenceEvent((0, 1, 0))

    def add(check: str, nominal: int, measured: float, expected: float) -> None:
        passed = abs(measured / expected - 1) <= tolerance
        rows.append(
            dict(
                check=check,
                nominal_hz=nominal,
                measured=measured,
                expected=expected,
                passed=bool(passed),
            ),
        )

    for f in p["nominal_hz"]:
        front = PositiveSequenceFrontEnd(fs, f)
        delay = fs / (4 * f)
        ramp = seq.clean_record(p, balanced, f, "ramp", 0.7)
        after = hann3c(front.run(ramp.abc)[0], f)[0]
        before = hann3c(clarke(ramp.abc), f)[0]
        late = slice(*p["windows_samples"]["rec_late"])
        bias = float((after - before)[late].mean())
        add("delay bias Hz", f, bias, 2 * delay / (2 * fs))

        noise = np.random.default_rng([p["calibration_seed"], 99]).standard_normal(
            (400_000, 3),
        )
        out, ok = front.run(noise)
        x = delay - math.floor(delay)
        taps = [
            math.prod((x - j) / (i - j) for j in range(-1, 3) if j != i)
            for i in range(-1, 3)
        ]
        add(
            "noise variance ratio",
            f,
            float(out.real[ok].var()),
            (1 + sum(h * h for h in taps)) / 6,
        )

        t = np.arange(4000) / fs
        turn = 2 * math.pi * (f - 1) * t
        third = 2 * math.pi / 3
        reverse = np.stack(
            [np.cos(turn), np.cos(turn + third), np.cos(turn - third)],
            1,
        )
        left, ok = front.run(reverse)
        leak = float(np.abs(left[ok]).mean())
        add("negative leakage pu", f, leak, math.sin(2 * math.pi * delay / (2 * fs)))

        decay = seq.clean_record(p, seq.event(p["cases"]["decay_0.6"]), f, "tone", 0.7)
        departure = decay.phase_a_hz - decay.reference_hz
        angle = np.unwrap(np.angle(decay.phasors.sum(axis=1)[6000:6003]))
        numeric = float((angle[1] - angle[0]) * fs / (2 * math.pi))
        expected = -(0.42 / 0.05) / (1 + 0.42**2) / (2 * math.pi)
        add("phase-a departure Hz", f, float(departure[6000]), expected)
        add("phase-a departure, differenced Hz", f, numeric, expected)
    return rows


def static_tables(p: Row, workers: int) -> dict[str, pd.DataFrame]:
    """Everything that does not depend on the random blocks."""
    settings = [(f, c) for f in p["nominal_hz"] for c in p["carriers"]]
    if workers == 1:
        parts = [controls(p, s) for s in settings]
    else:
        with ProcessPoolExecutor(min(workers, 4)) as pool:
            parts = list(pool.map(partial(controls, p), settings))
    scored, content = (
        pd.DataFrame([row for part in parts for row in part[i]]) for i in range(2)
    )
    declared = [
        PositiveSequenceFrontEnd(p["fs"], f).describe() for f in p["nominal_hz"]
    ]
    return dict(
        fixtures=pd.DataFrame(seq.fixtures(p)),
        access=pd.DataFrame(seq.suitability(p)),
        controls=scored,
        control_phasors=content,
        analytic=pd.DataFrame(analytic(p)),
        front_end=pd.DataFrame(declared),
    )


def save(table: pd.DataFrame, path: Path) -> None:
    packed = {"method": "gzip", "mtime": 0} if path.suffix == ".gz" else None
    table.to_csv(
        path,
        index=False,
        float_format="%.6g",
        lineterminator="\n",
        compression=packed,  # type: ignore[arg-type]
    )


def simulate(
    p: Row,
    split: str,
    blocks: int,
    workers: int,
) -> list[pd.DataFrame]:
    task = partial(trial, p, p[split + "_seed"])
    if workers == 1:
        parts = [task(b) for b in range(blocks)]
    else:
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(task, range(blocks)))
    return [pd.DataFrame([row for part in parts for row in part[i]]) for i in range(4)]


def undefined_shares(rows: pd.DataFrame) -> pd.DataFrame:
    """Aggregate the share of undefined instants with a valid report."""
    keys = ["nominal_hz", "carrier", "case", "method", "track"]
    group = rows.groupby(keys, sort=False)
    return group.reported.agg(["mean", "min"]).reset_index()


def run(split: str, output: Path, workers: int, blocks: int | None) -> Row:
    """Write a new folder with raw trials, tables and hashes."""
    p = seq.load_protocol()
    planned = p["blocks"] if blocks is None else blocks
    if not 1 <= planned <= p["blocks"]:
        raise ValueError("Blocks outside the registered range")
    if split == "calibration" and planned > 4:
        raise ValueError("The calibration split is limited to 4 blocks")
    started = time.perf_counter()
    trials, inputs, undefined, failures = simulate(p, split, planned, workers)
    if inputs.input_sha256.duplicated().any():
        raise ValueError("Two records share the same input")
    tables = static_tables(p, workers)
    tables["effects"] = effects(trials, p, planned)
    tables["tails"] = tails(trials, planned)
    if planned % 4 == 0:
        tables["quadrants"] = quadrants(trials, planned)
    tables["undefined"] = undefined_shares(undefined)
    result = dict(
        id=p["version"],
        protocol_sha256=seq.PROTOCOL_SHA256,
        split=split,
        blocks=planned,
        reduced=planned != p["blocks"],
        records=len(inputs),
        method_failures=len(failures),
        fixtures_passed=bool(tables["fixtures"].passed.all()),
        analytic_passed=bool(tables["analytic"].passed.all()),
    )
    with new_directory(output) as stage:
        save(trials, stage / "trials.csv.gz")
        save(inputs, stage / "inputs.csv.gz")
        save(trials[trials.block < SAMPLE_BLOCKS], stage / "sample.csv.gz")
        if len(failures):
            save(failures, stage / "failures.csv")
        for name, table in tables.items():
            packed = name in ("effects", "tails", "quadrants", "controls")
            save(table, stage / f"{name}.csv{'.gz' if packed else ''}")
        write_json(stage / "result.json", result)
        write_json(
            stage / "manifest.json",
            {f.name: file_hash(f) for f in sorted(stage.iterdir())},
        )
    return result | dict(seconds=round(time.perf_counter() - started, 1))


def display(effect: pd.DataFrame, tail: pd.DataFrame) -> pd.DataFrame:
    """Registered display: ramp carrier, settled and rec_early, both tracks."""
    chosen = effect[
        (effect.contrast != "ratio")
        & (effect.carrier == "ramp")
        & effect.window.isin(["settled", "rec_early"])
    ]
    spread = tail.pivot(index=KEY, columns="track", values=["median", "max"])
    spread.columns = [f"{stat}_{track}" for stat, track in spread.columns]
    names = [
        "rmse_baseline",
        "rmse",
        "rmse_change",
        "rmse_change_lo",
        "rmse_change_hi",
    ]
    table = chosen[["contrast", *KEY, "eligible", "reason", *names]]
    return table.merge(spread.reset_index(), on=KEY, validate="1:1")


def publish(source: Path, target: Path = EVIDENCE) -> None:
    """Copy the tables of a complete confirmation run and hash them."""
    result = json.loads((source / "result.json").read_text(encoding="utf8"))
    if result["split"] != "confirmation" or result["reduced"]:
        raise ValueError("Only the complete confirmation run is published")
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf8"))
    for name, expected in manifest.items():
        if file_hash(source / name) != expected:
            raise ValueError(f"{name} changed after the run")
    (target / "manifest.json").unlink(missing_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    for name in manifest:
        if name not in ("trials.csv.gz", "inputs.csv.gz"):
            shutil.copyfile(source / name, target / name)
    table = display(
        pd.read_csv(source / "effects.csv.gz"),
        pd.read_csv(source / "tails.csv.gz"),
    )
    save(table, target / "display.csv")
    published = {
        f.name: file_hash(f)
        for f in sorted(target.iterdir())
        if f.suffix in (".csv", ".gz", ".json")
    }
    published.pop("manifest.json", None)
    write_json(target / "manifest.json", dict(run=manifest, published=published))


def differences(
    found: pd.DataFrame,
    stored: pd.DataFrame,
    rtol: float = 1e-3,
    atol: float = 1e-6,
) -> list[str]:
    """Compare two tables column by column. The text must match exactly."""
    if list(found) != list(stored) or len(found) != len(stored):
        return ["shape"]
    bad = []
    for name in found:
        a, b = found[name], stored[name]
        if pd.api.types.is_float_dtype(b) or pd.api.types.is_float_dtype(a):
            same = np.isclose(
                a.astype(float),
                b.astype(float),
                rtol=rtol,
                atol=atol,
                equal_nan=True,
            )
        else:
            same = (a.fillna("").astype(str) == b.fillna("").astype(str)).to_numpy()
        if not same.all():
            bad.append(f"{name}: {int((~same).sum())} rows")
    return bad


def round_trip(table: pd.DataFrame, folder: Path) -> pd.DataFrame:
    """Give a new table the precision and types of a stored one."""
    path = folder / "table.csv"
    save(table, path)
    return pd.read_csv(path)


def check(workers: int, complete: Path | None, folder: Path = EVIDENCE) -> list[str]:
    """Return the disagreements with the stored evidence, if any."""
    p = seq.load_protocol()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    bad = [
        f"{name}: hash"
        for name, expected in manifest["published"].items()
        if file_hash(folder / name) != expected
    ]
    rebuilt = ("effects", "tails", "quadrants", "display")
    with TemporaryDirectory() as temp:
        fresh = static_tables(p, workers)
        sample = simulate(p, "confirmation", SAMPLE_BLOCKS, workers)
        fresh["sample"], fresh["undefined_sample"] = sample[0], sample[2]
        if complete is not None:
            if (
                file_hash(complete / "trials.csv.gz")
                != manifest["run"]["trials.csv.gz"]
            ):
                bad.append("trials.csv.gz: hash")
            trials = pd.read_csv(complete / "trials.csv.gz", keep_default_na=True)
            trials["reason"] = trials.reason.fillna("")
            fresh["effects"] = effects(trials, p, p["blocks"])
            fresh["tails"] = tails(trials, p["blocks"])
            fresh["quadrants"] = quadrants(trials, p["blocks"])
            fresh["display"] = display(
                round_trip(fresh["effects"], Path(temp)),
                round_trip(fresh["tails"], Path(temp)),
            )
            # The raw trials lack these rows, so repeat the one case that has them.
            lost = {"near_zero_v1": p["cases"]["near_zero_v1"]}
            repeated = simulate(
                p | dict(cases=lost),
                "confirmation",
                p["blocks"],
                workers,
            )
            fresh["undefined"] = undefined_shares(repeated[2])
        for name, table in fresh.items():
            place = SUPPLEMENT if name == "undefined_sample" else folder
            stored = next(place.glob(f"{name}.csv*"))
            # Trials keep six digits. Errors of 10 Hz cancel in some interval ends.
            atol = 1e-5 if name in rebuilt else 1e-6
            found = differences(
                round_trip(table, Path(temp)),
                pd.read_csv(stored),
                atol=atol,
            )
            bad += [f"{name}.{text}" for text in found]
    if not (fresh["fixtures"].passed.all() and fresh["analytic"].passed.all()):
        bad.append("a fixture or closed form fails")
    return bad


def timing(repeats: int = 5) -> Row:
    """Machine-dependent CPU time per sample. Not part of the check."""
    p = seq.load_protocol()
    out: Row = {}
    for f in p["nominal_hz"]:
        x = seq.clean_record(p, SequenceEvent((0, 1, 0)), f, "tone", 0.7).abc
        rows = x.tolist()
        front = PositiveSequenceFrontEnd(p["fs"], f)
        streamed, whole = [], []
        for _ in range(repeats):
            front.reset()
            started = time.perf_counter()
            for a, b, c in rows:
                front.update(a, b, c)
            streamed.append((time.perf_counter() - started) / len(x) * 1e6)
            started = time.perf_counter()
            front.run(x)
            whole.append((time.perf_counter() - started) / len(x) * 1e6)
        out[f"{f}_hz"] = dict(
            update_us=round(float(np.median(streamed)), 3),
            run_us=round(float(np.median(whole)), 3),
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        choices=("run", "publish", "timing", "sample"),
    )
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--split", choices=("calibration", "confirmation"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--run", type=Path, help="folder of a complete run")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--blocks", type=int, help="reduced run, not the study")
    args = parser.parse_args()
    if args.check:
        bad = check(args.workers, args.run)
        print("\n".join(bad) if bad else "sequence-226-v1 evidence reproduced")
        raise SystemExit(bool(bad))
    if args.action == "run" and args.split and args.output:
        print(json.dumps(run(args.split, args.output, args.workers, args.blocks)))
    elif args.action == "publish" and args.run:
        publish(args.run)
    elif args.action == "sample":
        rows = simulate(
            seq.load_protocol(),
            "confirmation",
            SAMPLE_BLOCKS,
            args.workers,
        )
        SUPPLEMENT.mkdir(parents=True, exist_ok=True)
        save(rows[2], SUPPLEMENT / "undefined_sample.csv")
    elif args.action == "timing":
        print(json.dumps(timing()))
    else:
        parser.error("Choose run (--split, --output), publish (--run) or --check")


if __name__ == "__main__":
    main()
