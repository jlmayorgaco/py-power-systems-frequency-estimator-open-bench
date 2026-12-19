"""Evaluate actual registry policies on the fifteen deterministic #230 signals."""

from __future__ import annotations

import argparse
import csv
from itertools import product
from math import acos, pi
from pathlib import Path

import numpy as np
from scripts.outlier_audit import RECORDS, WINDOWS, metrics, record
from scripts.outlier_rls import replay

from openfreqbench.application.control_audit import COUNT, EVENT, FS, Trace
from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator


def first_interval(trace, reference):
    """Start of the first 20 ms run within 0.1 Hz in the post-grid window."""
    if trace.valid is None:
        raise ValueError("Required validity mask")
    ok = trace.valid & np.isfinite(trace.hz) & (np.abs(trace.hz - reference) <= 0.1)
    width = FS // 50
    counts = np.convolve(ok[EVENT + 1 :], np.ones(width, dtype=int), "valid")
    starts = np.flatnonzero(counts == width)
    return (int(starts[0]) + 1) * 1000 / FS if starts.size else None


def measure(case, startup, covariance):
    t, v, ref, onset = record(case)
    model = RLSEstimator(
        config=dict(startup_policy=startup, covariance_policy=covariance),
    )
    hz = np.empty(COUNT)
    valid = np.zeros(COUNT, dtype=bool)
    fits = []
    raw, bounded = [], []
    for i, z in enumerate(v):
        fit = (
            model._decim_cnt + 1 == model._decim
            and len(model._y_sr) >= model._startup_lags
        )
        output = model.update(float(z), float(t[i]))
        hz[i] = output.frequency_hz
        valid[i] = output.valid
        if fit:
            fits.append(i)
            a = model._theta[0] / 2
            raw.append(acos(a) / (2 * pi * model._dt_eff) if abs(a) <= 1 else np.nan)
            bounded.append(model._f_buf[-1])
    trace = Trace(hz, valid)
    raw = np.asarray(raw)
    changed = ~np.isfinite(raw) | (np.abs(raw - bounded) > 1e-8)
    expected, _, _ = replay(
        v,
        full_history=startup == "measured-v1",
        complete_covariance=covariance == "joseph-v1",
    )
    np.testing.assert_allclose(hz[valid], expected[valid], rtol=0, atol=1e-8)
    np.testing.assert_array_equal(
        valid,
        np.arange(COUNT) >= model.structural_latency_samples() - 1,
    )
    summary = dict(
        case=case,
        startup=startup,
        covariance=covariance,
        onset_index=onset,
        first_pair_index=2 * model._decim - 1,
        first_fit_index=fits[0],
        first_valid_index=int(np.flatnonzero(valid)[0]),
        fits=len(fits),
        limited_fits=int(changed.sum()),
        out_of_domain=int((~np.isfinite(raw)).sum()),
        warmup_missing_ms=metrics(trace, ref, WINDOWS["pre"])["missing_ms"],
        first_20ms_in_band_ms=first_interval(trace, ref),
        **metrics(trace, ref, WINDOWS["post"]),
    )
    return summary, dict(
        time_s=t,
        voltage_pu=v,
        reference_hz=ref,
        output_hz=hz,
        valid=valid,
        fit_index=fits,
        pre_limit_hz=raw,
        limited_hz=bounded,
        limit_active=changed,
    )


def campaign(folder):
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    for case, startup, covariance in product(
        RECORDS,
        ("padded-v1", "measured-v1"),
        ("legacy-v1", "joseph-v1"),
    ):
        row, trace = measure(case, startup, covariance)
        rows.append(row)
        np.savez_compressed(folder / f"{case}-{startup}-{covariance}.npz", **trace)
    with (folder / "policies.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    campaign(parser.parse_args().output)
