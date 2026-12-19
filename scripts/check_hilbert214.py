"""Independent convolution audit of registered Hilbert outputs and CSV reductions."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

FS = 10000
POLICIES = ("legacy", "median5")


def oracle(v, median):
    # Construct the analytic bandpass from the registered prototype independently.
    t = (np.arange(64) - 31.5) / 1000
    p = np.sinc(80 * t) * np.kaiser(64, 10)
    kernel = np.repeat(p * np.exp(2j * np.pi * 60 * t), 10)
    kernel *= 2 / (10 * p.sum())
    x = (
        np.median(np.lib.stride_tricks.sliding_window_view(v, 5), axis=1)
        if median
        else v
    )
    z = fftconvolve(x, np.conj(kernel[::-1]), mode="valid")
    length = 650 + (4 if median else 0)
    starts = np.arange(0, len(v) - length + 1, 16)
    frames = np.lib.stride_tricks.sliding_window_view(v, length)[starts]
    peaks = np.max(np.abs(frames), axis=1)
    safe = np.maximum(peaks, 1e-300)
    nonflat = (peaks > 1e-12) & (np.ptp(frames / safe[:, None], axis=1) > 1e-12)
    if median:
        mframes = np.lib.stride_tricks.sliding_window_view(x, 650)[starts]
        scale = np.max(np.abs(mframes), axis=1)
        safe = np.maximum(scale, 1e-300)
        nonflat &= scale / np.maximum(peaks, 1e-300) > 1e-12
        nonflat &= np.ptp(mframes / safe[:, None], axis=1) > 1e-12
    windows = np.lib.stride_tricks.sliding_window_view(z, 11)[starts] / safe[:, None]
    magnitude = np.min(np.abs(windows), axis=1)
    increments = np.angle(windows[:, 1:] * np.conj(windows[:, :-1]))
    freq = increments.mean(axis=1) * FS / (2 * np.pi)
    valid = nonflat & (magnitude >= 0.1) & (freq >= 40) & (freq <= 80)
    out = np.full(len(v), np.nan)
    for i, start in enumerate(starts):
        end = starts[i + 1] + length - 1 if i + 1 < len(starts) else len(v)
        out[start + length - 1 : end] = freq[i] if valid[i] else np.nan
    return out


def close(a, b, atol=2e-7):
    return np.allclose(a, b, rtol=0, atol=atol, equal_nan=True)


def number(s):
    return None if s == "" else float(s)


def required_records():
    controls = ("clean", "single-positive", "single-negative", "flat", "step", "burst")
    return (
        {("audit214", 60.0, 73410 + i) for i in range(60)}
        | {("audit238", 60.0, 238500 + i) for i in range(60)}
        | {("holdout", f, 614200 + i) for i in range(60) for f in (50.0, 57.375, 60.0)}
        | {(name, 60.0, -1) for name in controls}
    )


def main(root, original):
    rows = list(csv.DictReader((root / "blocks.csv").open(encoding="utf8")))
    requested = required_records()
    actual_rows = {(r["case"], float(r["nominal"]), int(r["seed"])) for r in rows}
    if actual_rows != requested or len(rows) != len(requested):
        raise ValueError("Missing, duplicate or unexpected registered blocks")
    errors = []
    worst = 0.0
    count = 0
    groups = {}
    for row in rows:
        case, hz, seed = row["case"], float(row["nominal"]), int(row["seed"])
        path = root / f"{case}-{hz}-{seed}.npz"
        with np.load(path) as a:
            v, truth, y = a["voltage"], a["reference"], a["estimates"]
        key = path.name
        expected_length = 20000 if case == "audit214" else 8001
        if (
            v.shape != (expected_length,)
            or truth.shape != v.shape
            or y.shape != (2, expected_length)
        ):
            raise ValueError("Unexpected waveform grid")
        if case == "flat":
            reference = np.full(len(v), np.nan)
        elif case == "step":
            reference = np.where(np.arange(len(v)) < 3000, 60.0, 63.0)
        else:
            reference = np.full(len(v), hz)
        if not np.array_equal(truth, reference, equal_nan=True):
            errors.append(key + ": reference")
        if np.isinf(y).any():
            errors.append(key + ": infinite output")
        if (
            len(v) != int(row["samples"])
            or hashlib.sha256(v.astype("<f8").tobytes()).hexdigest() != row["sha256"]
        ):
            errors.append(key + ": input identity")
        for j, policy in enumerate(POLICIES):
            expected = oracle(v, bool(j))
            if not np.array_equal(np.isfinite(expected), np.isfinite(y[j])):
                errors.append(key + ": mask " + policy)
            common = np.isfinite(expected) & np.isfinite(y[j])
            if common.any():
                err = float(np.max(np.abs(expected[common] - y[j, common])))
                worst = max(worst, err)
                if err > 2e-7:
                    errors.append(key + ": value " + policy)
            ok = np.isfinite(y[j])
            support = ok[3001:8001] & np.isfinite(truth[3001:8001])
            first = int(np.flatnonzero(ok)[0]) if ok.any() else None
            e = y[j, 3001:8001][support] - truth[3001:8001][support]
            rmse = float(np.sqrt(np.mean(e**2))) if len(e) else None
            if (
                int(row[policy + "_valid"]) != ok.sum()
                or number(row[policy + "_first"]) != first
                or int(row[policy + "_support"]) != support.sum()
                or not close(
                    number(row[policy + "_rmse"]) if rmse is not None else np.nan,
                    rmse if rmse is not None else np.nan,
                )
            ):
                errors.append(key + ": reduction " + policy)
        shared = np.isfinite(y[:, 3001:8001]).all(axis=0) & np.isfinite(
            truth[3001:8001],
        )
        delta = None
        if shared.sum() >= 4750:
            e = (y[:, 3001:8001] - truth[3001:8001])[:, shared]
            r = np.sqrt(np.mean(e**2, axis=1))
            delta = float(r[1] - r[0])
        actual = number(row["delta_hz"])
        if (
            int(row["shared"]) != shared.sum()
            or (actual is None) != (delta is None)
            or (delta is not None and not close(actual, delta))
        ):
            errors.append(key + ": shared reduction")
        groups.setdefault((case, hz), []).append(row)
        count += 1
    matches = []
    for block in range(60):
        source = original / f"G3_E13_Impulsive_Outliers-{block:02d}.npz"
        replay = root / f"audit238-60.0-{238500+block}.npz"
        with np.load(source) as a, np.load(replay) as b:
            n = len(b["voltage"])
            good = np.array_equal(a["voltage"][:n], b["voltage"]) and np.array_equal(
                a["reference"][:n],
                b["reference"],
            )
            method_index = [m["name"] for m in json.loads(str(a["methods"]))].index(
                "Hilbert_IF",
            )
            if not close(a["hz"][method_index, :n], b["estimates"][0]):
                errors.append(f"original #238 block {block}: legacy output mismatch")
        matches.append(bool(good))
        if not good:
            errors.append(f"original #238 block {block}: input mismatch")
    summary = list(csv.DictReader((root / "summary.csv").open(encoding="utf8")))
    if len(summary) != len(groups) or {
        (r["case"], float(r["nominal"])) for r in summary
    } != set(groups):
        errors.append("summary group count")
    for row in summary:
        group = groups[(row["case"], float(row["nominal"]))]
        effects = [number(r["delta_hz"]) for r in group if r["delta_hz"]]
        if int(row["blocks"]) != len(group) or int(row["eligible"]) != len(effects):
            errors.append("summary counts")
        for policy in POLICIES:
            vals = [number(r[policy + "_rmse"]) for r in group if r[policy + "_rmse"]]
            if (
                int(row[policy + "_empty"])
                != sum(int(r[policy + "_valid"]) == 0 for r in group)
                or int(row[policy + "_supported"])
                != sum(int(r[policy + "_support"]) >= 4750 for r in group)
                or (
                    bool(vals)
                    and not close(
                        number(row[policy + "_observed_mean_hz"]),
                        np.mean(vals),
                    )
                )
            ):
                errors.append("summary " + policy)
        expected = float(np.mean(effects)) if len(effects) >= 57 else None
        actual = number(row["paired_delta_hz"])
        if (actual is None) != (expected is None) or (
            expected is not None and not close(actual, expected)
        ):
            errors.append("summary paired delta")
    return dict(
        records=count,
        summary_groups=len(summary),
        original_238_inputs_equal=sum(matches),
        original_238_blocks=len(matches),
        max_frequency_error_hz=worst,
        errors=errors,
        passed=not errors,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path("artifacts/stable/hilbert214"))
    p.add_argument(
        "--original",
        type=Path,
        default=Path("artifacts/program/qualify238/traces"),
    )
    p.add_argument(
        "--output",
        type=Path,
        default=Path("artifacts/stable/audit214.json"),
    )
    args = p.parse_args()
    report = main(args.root, args.original)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report))
    raise SystemExit(0 if report["passed"] else 1)
