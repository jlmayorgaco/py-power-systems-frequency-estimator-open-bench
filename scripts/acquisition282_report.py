"""Offline reproduction and paired reporting for protocol acquisition-282-v1."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import hashlib
import json
from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd
from scripts.acquisition282 import (
    EVENT,
    Acquisition,
    N,
    Record,
    acquire,
    estimates,
    labels,
    waveform,
)
from scripts.noise225 import estimate, noise_record, phase_draw
from scripts.noise225_report import WINDOWS, digest, validate_seeds

from openfreqbench.io.trace_store import file_hash, new_directory, write_json

PROTOCOL = Path(__file__).resolve().parents[1] / (
    "docs/next/protocols/acquisition282.json"
)
PROTOCOL_SHA256 = "749b03e3c1a931f90f01cddd00a2bd4a68fafb26716d679d242fd2cbdcac6716"
METHODS = ("crossing", "hann3c", "ipdft")
CELL = ["nominal_hz", "severity", "noise", "condition", "method"]
Row = dict[str, Any]


def load_protocol(path: Path = PROTOCOL) -> Row:
    text = path.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest() != PROTOCOL_SHA256:
        raise ValueError("Protocol acquisition-282-v1 changed")
    p = json.loads(text)
    validate_seeds(p)
    return dict(p)


def condition(p: Row, name: str) -> Acquisition:
    raw = dict(p["conditions"][name])
    if "gap" in raw:
        raw["gap"] = tuple(raw["gap"])
    return Acquisition(
        adc_range_pu=p["adc_range_pu"],
        linear_delay_samples=p["linear_delay_samples"],
        **raw,
    )


def score(
    pair: tuple[np.ndarray, np.ndarray],
    base: tuple[np.ndarray, np.ndarray],
    reference: np.ndarray,
    span: tuple[int, int],
    min_support: float,
) -> Row:
    """Score both estimates on common instants and keep the planned count."""
    window = slice(*span)
    y, y0, ref = pair[0][window], base[0][window], reference[window]
    shared = pair[1][window] & base[1][window] & np.isfinite(ref)
    expected, common = len(ref), int(shared.sum())
    row: Row = dict(
        expected=expected,
        available=int(pair[1][window].sum()),
        common=common,
        eligible=common >= min_support * expected,
    )
    names = ("rmse", "rmse_baseline", "bias_change", "rmse_change", "change_rms")
    if not row["eligible"]:
        return row | dict.fromkeys(names, np.nan)
    e, e0 = (y - ref)[shared], (y0 - ref)[shared]
    rmse, rmse0 = (float(np.sqrt(np.mean(x**2))) for x in (e, e0))
    change = e - e0
    values = (
        rmse,
        rmse0,
        float(change.mean()),
        rmse - rmse0,
        float(np.sqrt(np.mean(change**2))),
    )
    return row | dict(zip(names, values, strict=True))


def recovery(
    pair: tuple[np.ndarray, np.ndarray],
    base: tuple[np.ndarray, np.ndarray],
    back: int,
    tolerance: float,
) -> float:
    """Milliseconds until the change stays within tolerance, NaN if censored."""
    away = ~(pair[1] & base[1])
    away |= ~(np.abs(pair[0] - base[0]) <= tolerance)
    late = np.flatnonzero(away[back:])
    if not late.size:
        return 0.0
    if late[-1] == len(away) - back - 1:
        return float("nan")
    return float((late[-1] + 1) / 10)


def diagnose(record: Record, base: Record, spec: Acquisition) -> Row:
    """Measure what was applied without using any estimator."""
    limit = spec.clip_pu if spec.clip_pu is not None else np.inf
    difference = (record.delivered - base.delivered)[record.observed]
    return dict(
        input_sha256=digest(record.voltage),
        reference_sha256=digest(record.reference_hz),
        clock_mean_us=float(1e6 * record.offset_s.mean()),
        clock_end_us=float(1e6 * record.offset_s[-1]),
        clock_std_us=float(1e6 * record.offset_s.std()),
        clipped_fraction=float(np.mean(np.abs(record.analog) > limit)),
        lost_fraction=float(1 - record.observed.mean()),
        input_change_rms_pu=float(np.sqrt(np.mean(difference**2))),
        repair_latency_samples=spec.latency_samples(),
    )


def trial(p: Row, seed: int, block: int) -> tuple[list[Row], list[Row], list[Row]]:
    """Run one block. Every condition shares its phase and innovations."""
    identity = [seed, block]
    phase = phase_draw(identity)
    scores: list[Row] = []
    diagnostics: list[Row] = []
    recoveries: list[Row] = []
    for kind in p["noise_kinds"]:
        noise, _ = noise_record(kind, N, identity, snr_db=p["snr_db"])
        for nominal in p["nominal_hz"]:
            for severity in p["severities"]:
                key = dict(
                    block=block,
                    nominal_hz=nominal,
                    severity=severity,
                    noise=kind,
                )
                args = (severity, phase, nominal, noise)
                base = acquire(*args, condition(p, "baseline"), identity)
                y0 = estimates(base.voltage, nominal)
                for name in p["conditions"]:
                    spec = condition(p, name)
                    record = acquire(*args, spec, identity)
                    if not np.array_equal(record.reference_hz, base.reference_hz):
                        raise ValueError("An input perturbation changed the reference")
                    y = estimates(record.voltage, nominal)
                    diagnostics.append(
                        key | dict(condition=name) | diagnose(record, base, spec),
                    )
                    for method in METHODS:
                        label = key | dict(condition=name, method=method)
                        for window, span in WINDOWS.items():
                            scores.append(
                                label
                                | dict(window=window)
                                | score(
                                    y[method],
                                    y0[method],
                                    base.reference_hz,
                                    span,
                                    p["min_support"],
                                ),
                            )
                        if spec.gap is not None and spec.gap[1] < N:
                            recoveries.append(
                                label
                                | dict(
                                    recovery_ms=recovery(
                                        y[method],
                                        y0[method],
                                        spec.gap[1],
                                        p["recovery_hz"],
                                    ),
                                ),
                            )
    return scores, diagnostics, recoveries


def summarize(frame: pd.DataFrame, p: Row, blocks: int) -> pd.DataFrame:
    """Resample whole blocks. Withhold a cell unless every block qualifies."""
    rng = np.random.default_rng(p["bootstrap_seed"])
    indices = rng.integers(0, blocks, (p["bootstrap_reps"], blocks))
    rows = []
    for key, unsorted in frame.groupby([*CELL, "window"], sort=False):
        part = unsorted.sort_values("block")
        if not np.array_equal(part.block, np.arange(blocks)):
            raise ValueError("Incomplete paired blocks")
        row = dict(zip([*CELL, "window"], key, strict=True))
        row |= dict(
            planned=blocks,
            eligible=int(part.eligible.sum()),
            availability=float(part.available.sum() / part.expected.sum()),
        )
        for name in ("rmse", "rmse_baseline"):
            row[name] = float(part[name].mean(skipna=False))
        for name in ("rmse_change", "bias_change", "change_rms"):
            x = part[name].to_numpy()
            means = x[indices].mean(axis=1)
            row[name] = float(x.mean())
            row[f"{name}_lo"], row[f"{name}_hi"] = (
                float(q) for q in np.percentile(means, [2.5, 97.5])
            )
        rows.append(row)
    return pd.DataFrame(rows)


def summarize_recovery(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep censored records in the denominator."""
    return (
        frame.groupby(CELL, sort=False)
        .recovery_ms.agg(
            planned="size",
            recovered="count",
            median_ms="median",
            max_ms="max",
        )
        .reset_index()
    )


def analytic_checks(
    summary: pd.DataFrame,
    diagnostics: pd.DataFrame,
    p: Row,
) -> list[Row]:
    """Compare clean records with closed forms, within the registered tolerance."""
    clean = diagnostics[(diagnostics.noise == "clean")]
    tone = clean[clean.severity == "tone"]
    late = summary[(summary.noise == "clean") & (summary.window == "late")]
    rows = []

    def add(check: str, nominal: int, measured: float, expected: float) -> None:
        error = abs(measured / expected - 1)
        rows.append(
            dict(
                check=check,
                nominal_hz=nominal,
                measured=measured,
                expected=expected,
                passed=bool(error <= p["analytic_tolerance"]),
            ),
        )

    for f in p["nominal_hz"]:
        for name in p["conditions"]:
            spec = condition(p, name)
            if name == "combined":
                continue
            part = tone[(tone.nominal_hz == f) & (tone.condition == name)]
            rms = float(np.sqrt(np.mean(part.input_change_rms_pu**2)))
            if spec.jitter_us:
                # First order: slope of a unit sine times the clock error.
                slope = 2 * np.pi * f / np.sqrt(2)
                add(f"{name} input rms pu", f, rms, slope * spec.jitter_us * 1e-6)
            if spec.adc_bits:
                step = 2 * spec.adc_range_pu / 2**spec.adc_bits
                add(f"{name} input rms pu", f, rms, step / np.sqrt(12))
            if spec.clip_pu:
                expected = 1 - 2 / np.pi * np.arcsin(spec.clip_pu)
                add(f"{name} fraction", f, part.clipped_fraction.mean(), expected)
            if spec.loss_prob:
                add(f"{name} fraction", f, part.lost_fraction.mean(), spec.loss_prob)
            for method in METHODS:
                cell = late[
                    (late.nominal_hz == f)
                    & (late.condition == name)
                    & (late.method == method)
                ].set_index("severity")
                if spec.drift_ppm:
                    add(
                        f"{name} {method} bias Hz",
                        f,
                        cell.bias_change["tone"],
                        f * spec.drift_ppm * 1e-6,
                    )
                if name == "repair_linear_only" and method == "hann3c":
                    # A -2 Hz/s ramp read late by the delay looks higher.
                    add(
                        f"{name} {method} ramp bias Hz",
                        f,
                        cell.bias_change["ramp"],
                        2 * spec.latency_samples() / p["fs"],
                    )
    return rows


def anchor(p: Row, seed: int) -> list[Row]:
    """Baseline ripple on a clean tone, including the rectangular 225 windows."""
    phase = phase_draw([seed, 0])
    rows = []
    for f in p["nominal_hz"]:
        v = waveform("tone", phase, f, labels())
        found = {k: y for k, (y, _) in estimates(v, f).items()}
        if f == 60:
            found |= {"demod20": estimate(v, 200), "demod40": estimate(v, 400)}
        for method, y in found.items():
            error = y[EVENT + 1 :] - f
            rows.append(
                dict(
                    nominal_hz=f,
                    method=method,
                    rmse_hz=float(np.sqrt(np.mean(error**2))),
                ),
            )
    return rows


def run(split: str, output: Path, workers: int = 1, blocks: int | None = None) -> Row:
    """Write a new folder. Fewer blocks than registered are labelled reduced."""
    p = load_protocol()
    seed = p[split + "_seed"]
    planned = p["blocks"] if blocks is None else blocks
    if not 1 <= planned <= p["blocks"]:
        raise ValueError("Blocks outside the registered range")
    started = time.perf_counter()
    task = partial(trial, p, seed)
    if workers == 1:
        parts = [task(b) for b in range(planned)]
    else:
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(task, range(planned)))
    scores, diagnostics, recoveries = (
        pd.DataFrame([row for part in parts for row in part[i]]) for i in range(3)
    )
    references = diagnostics.groupby(["nominal_hz", "severity"]).reference_sha256
    if references.nunique().max() != 1:
        raise ValueError("The reference differs between conditions")
    summary = summarize(scores, p, planned)
    checks = analytic_checks(summary, diagnostics, p)
    result = dict(
        id=p["version"],
        protocol_sha256=PROTOCOL_SHA256,
        split=split,
        blocks=planned,
        reduced=planned != p["blocks"],
        records=len(diagnostics),
        checks_passed=all(row["passed"] for row in checks),
    )
    with new_directory(output) as stage:
        for name, table in (
            ("trials.csv.gz", scores),
            ("diagnostics.csv.gz", diagnostics),
            ("recovery_trials.csv.gz", recoveries),
        ):
            table.to_csv(
                stage / name,
                index=False,
                compression={"method": "gzip", "mtime": 0},
            )
        for name, table in (
            ("summary.csv", summary),
            ("primary.csv", summary[summary.window == "primary"]),
            ("recovery.csv", summarize_recovery(recoveries)),
            ("analytic.csv", pd.DataFrame(checks)),
            ("anchor.csv", pd.DataFrame(anchor(p, seed))),
        ):
            table.to_csv(
                stage / name,
                index=False,
                float_format="%.6g",
                lineterminator="\n",
            )
        write_json(stage / "result.json", result)
        write_json(
            stage / "manifest.json",
            {f.name: file_hash(f) for f in sorted(stage.iterdir())},
        )
    return result | dict(seconds=round(time.perf_counter() - started, 1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--split",
        choices=("calibration", "confirmation"),
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--blocks", type=int, help="reduced run, not the study")
    args = parser.parse_args()
    result = run(args.split, args.output, args.workers, args.blocks)
    print(json.dumps(result))
    # The loss-rate tolerance assumes the registered 60 blocks.
    if not result["checks_passed"] and not result["reduced"]:
        raise SystemExit("Analytic checks failed")


if __name__ == "__main__":
    main()
