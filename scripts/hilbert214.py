"""Reproduce impulse failures and score a separately registered Hilbert policy."""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
from pathlib import Path

import numpy as np

from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.scenarios.g3.e13_impulsive_outliers import G3_E13_Impulsive_Outliers

PROFILE = Path(__file__).resolve().parents[1] / "docs/next/protocols/hilbert214.json"
LOCK = "9d23bf75a7610067ab239e517c15402aa619233efc115f528f74eabde2687def"
FS = 10000
POLICIES = ("legacy", "median5")


def estimate(v, policy):
    method = EstimatorRegistry.build("Hilbert_IF", {"fs": FS, "robust_policy": policy})
    row = np.full(len(v), np.nan)
    for i, value in enumerate(v):
        point = method.update(float(value), i / FS)
        if point.valid:
            if not math.isfinite(point.frequency_hz):
                raise ValueError("Nonfinite valid output")
            row[i] = point.frequency_hz
    return row


def controls():
    t = np.arange(8001) / FS
    v = np.sin(2 * np.pi * 60 * t)
    truth = np.full_like(t, 60)
    yield "clean", v, truth
    for sign, name in ((1, "single-positive"), (-1, "single-negative")):
        x = v.copy()
        x[3000] += 20 * sign
        yield name, x, truth
    yield "flat", np.zeros_like(v), np.full_like(v, np.nan)
    yield "step", np.sin(2 * np.pi * (60 * t + 3 * np.maximum(t - 0.3, 0))), np.where(
        t < 0.3,
        60.0,
        63.0,
    )
    x = v.copy()
    x[3000:3100] += 20
    yield "burst", x, truth


def trials():
    for case, start, n, tones in [
        ("audit214", 73410, 20000, [60.0]),
        ("audit238", 238500, 8001, [60.0]),
        ("holdout", 614200, 8001, [50.0, 57.375, 60.0]),
    ]:
        for hz in tones:
            for seed in range(start, start + 60):
                obj = G3_E13_Impulsive_Outliers(seed=seed, f_nom=hz).build().state
                yield case, hz, seed, obj.v[:n, 0], obj.f_true[:n]
    for control, x, ref in controls():
        yield control, 60.0, -1, x, ref


def rmse(diff):
    return float(np.sqrt(np.mean(diff**2))) if len(diff) else None


def measure(y, truth):
    if y.shape != (2, len(truth)) or len(truth) < 8001:
        raise ValueError("Invalid Hilbert grid")
    result = {}
    window = slice(3001, 8001)
    valid = np.isfinite(y)
    mask = valid[:, window] & np.isfinite(truth[window])
    common = mask.all(axis=0)
    for key, series, ok, usable in zip(POLICIES, y, valid, mask, strict=True):
        result[key + "_valid"] = int(ok.sum())
        result[key + "_first"] = int(np.argmax(ok)) if ok.any() else None
        result[key + "_support"] = int(usable.sum())
        result[key + "_rmse"] = rmse(series[window][usable] - truth[window][usable])
    result["shared"] = int(common.sum())
    result["delta_hz"] = None
    if common.sum() >= 4750:
        err = (y[:, window] - truth[window])[:, common]
        result["delta_hz"] = rmse(err[1]) - rmse(err[0])
    return result


def summarize(rows):
    keys = sorted({(r["case"], r["nominal"]) for r in rows})
    for case, hz in keys:
        group = [r for r in rows if (r["case"], r["nominal"]) == (case, hz)]
        effects = [r["delta_hz"] for r in group if r["delta_hz"] is not None]
        report = dict(case=case, nominal=hz, blocks=len(group), eligible=len(effects))
        for k in POLICIES:
            report[k + "_empty"] = sum(r[k + "_valid"] == 0 for r in group)
            report[k + "_supported"] = sum(r[k + "_support"] >= 4750 for r in group)
            values = [r[k + "_rmse"] for r in group if r[k + "_rmse"] is not None]
            report[k + "_observed_mean_hz"] = float(np.mean(values)) if values else None
        report["paired_delta_hz"] = (
            float(np.mean(effects)) if len(effects) >= 57 else None
        )
        yield report


def write(path, rows):
    with path.open("x", encoding="utf8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(out):
    if hashlib.sha256(PROFILE.read_text(encoding="utf8").encode()).hexdigest() != LOCK:
        raise ValueError("Registration changed")
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    seen = set()
    for case, hz, seed, v, truth in trials():
        digest = hashlib.sha256(v.astype("<f8").tobytes()).hexdigest()
        if seed >= 0:
            if digest in seen:
                raise ValueError("Repeated input")
            seen.add(digest)
        y = np.stack([estimate(v, k) for k in POLICIES])
        if case == "flat" and np.isfinite(y).any():
            raise ValueError("False output on silence")
        rows.append(
            dict(
                case=case,
                nominal=hz,
                seed=seed,
                sha256=digest,
                samples=len(v),
                **measure(y, truth),
            ),
        )
        np.savez_compressed(
            out / f"{case}-{hz}-{seed}.npz",
            voltage=v,
            reference=truth,
            estimates=y,
        )
    write(out / "blocks.csv", rows)
    write(out / "summary.csv", list(summarize(rows)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    run(p.parse_args().output)
