"""Reduce complete kalman212-v1 campaigns without refitting the filters."""

from __future__ import annotations

import argparse
import csv
import itertools
import json
from pathlib import Path

import numpy as np
from scripts.kalman212 import (
    ARMS,
    CFG,
    CONDITIONS,
    METHODS,
    POST,
    digest,
    identity,
    inputs,
    read_csv,
    seeds,
    select,
)


def as_number(value):
    return None if value in (None, "") else float(value)


def summarize(records):
    eligible = [row for row in records if row["status"] == "ok"]

    def stat(field, fn=np.mean):
        xs = [
            float(row[field]) for row in eligible if as_number(row[field]) is not None
        ]
        return float(fn(xs)) if xs else None

    return dict(
        blocks=len(records),
        eligible=len(eligible),
        coverage=float(np.mean([float(r["coverage"]) for r in records])),
        rmse_hz=stat("rmse_hz"),
        peak_hz=stat("peak_hz", max),
        settled=sum(as_number(row["settling_ms"]) is not None for row in eligible),
        settling_ms=stat("settling_ms", np.median),
        amp_bias_pu=stat("amp_bias_pu"),
        amp_ripple_pu=stat("amp_ripple_pu"),
        frequency_ripple_hz=stat("frequency_ripple_hz"),
    )


def delta(y, base, ref):
    valid = np.isfinite(y) & np.isfinite(base) & np.isfinite(ref)
    if valid.sum() < 2850:
        return None

    def rmse(z):
        return np.sqrt(np.mean((z[valid] - ref[valid]) ** 2))

    return float(rmse(y) - rmse(base))


def paired(values):
    n = len(values)
    out = dict(eligible=n, delta_hz=None, lo_hz=None, hi_hz=None)
    if n >= 57:
        boots = np.random.default_rng(512999).integers(0, n, size=(2000, n))
        lo, hi = np.percentile(np.asarray(values)[boots].mean(axis=1), [2.5, 97.5])
        out.update(delta_hz=float(np.mean(values)), lo_hz=float(lo), hi_hz=float(hi))
    return out


def write(path, rows):
    with path.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def reduce_study(folder):
    for stage, filename in [
        ("calibration", "calibration.csv"),
        ("validation", "results.csv"),
    ]:
        meta = json.loads((folder / (stage + ".json")).read_bytes())
        if meta["identity"] != identity() or meta["digest"] != digest(
            (folder / filename).read_bytes(),
        ):
            raise ValueError("Unexpected study revision or changed data")
    selection = select(read_csv(folder / "calibration.csv"))
    if selection != json.loads((folder / "selected.json").read_bytes()):
        raise ValueError("Changed selection")
    rows = read_csv(folder / "results.csv")
    index = {
        (
            int(r["nominal"]),
            int(r["slope"]),
            r["noise"],
            int(r["seed"]),
            r["method"],
            r["arm"],
        ): r
        for r in rows
    }
    held = list(seeds("validation"))
    if len(index) != len(rows) or set(index) != {
        (*c, s, m, a)
        for c, s, m, a in itertools.product(CONDITIONS, held, METHODS, ARMS)
    }:
        raise ValueError("Missing or duplicate evaluation records")
    summary = []
    pairs = []
    cross = []
    for cond in CONDITIONS:
        cell = dict(zip(("nominal", "slope", "noise"), cond, strict=True))
        for method, arm in itertools.product(METHODS, ARMS):
            group = [index[(*cond, seed, method, arm)] for seed in held]
            summary.append(dict(**cell, method=method, arm=arm, **summarize(group)))
        diffs = {(m, a, b): [] for m in METHODS for a, b in CFG["contrasts"]}
        group_diffs = {
            (m, b, a): [] for m, b in itertools.combinations(METHODS, 2) for a in ARMS
        }
        for seed in held:
            path = folder / "traces" / ("{}_{}_{}_{}.npz".format(*cond, seed))
            with np.load(path, allow_pickle=False) as data:
                v, ref, _ = inputs(*cond, seed)
                if not np.array_equal(data["voltage"], v) or not np.array_equal(
                    data["reference"],
                    ref,
                ):
                    raise ValueError("Input or reference mismatch")
                observed = data["frequency"][:, :, POST]

            def get(m, a, cond=cond, seed=seed, observed=observed):
                row = index[(*cond, seed, m, a)]
                if row["status"] != "ok":
                    return np.full(3000, np.nan)
                return observed[METHODS.index(m), ARMS.index(a)]

            for (m, a, b), ds in diffs.items():
                diff = delta(get(m, a), get(m, b), ref[POST])
                if diff is not None:
                    ds.append(diff)
            for (m, b, a), ds in group_diffs.items():
                diff = delta(get(m, a), get(b, a), ref[POST])
                if diff is not None:
                    ds.append(diff)
        for (m, a, b), ds in diffs.items():
            pairs.append(dict(**cell, method=m, arm=a, baseline=b, **paired(ds)))
        for (m, b, a), ds in group_diffs.items():
            cross.append(dict(**cell, arm=a, method=m, baseline=b, **paired(ds)))
    for name, table in (
        ("summary", summary),
        ("pairs", pairs),
        ("exploratory_methods", cross),
    ):
        write(folder / f"{name}.csv", table)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    reduce_study(parser.parse_args().study)
