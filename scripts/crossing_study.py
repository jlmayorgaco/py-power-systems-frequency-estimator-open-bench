"""Separate two-sided validity from positive-crossing detection and timing."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from multiprocessing import get_context
from pathlib import Path

import numpy as np
from scripts.outlier_audit import RECORDS, record
from scripts.rising_crossings import rising
from scripts.stream_panel import (
    Output,
    checked_input,
    errors,
    freshness,
    score,
    seal,
    summarize,
    table,
)

from openfreqbench.application.control_audit import EVENT as SHORT_EVENT
from openfreqbench.application.panel_protocol import file_sha
from openfreqbench.application.panel_signals import BLOCKS, EVENT, FS, PRIMARY
from openfreqbench.estimators.monophasic.f3_recursive.zero_crossing import (
    ZeroCrossingEstimator,
)

ARMS = {
    "rising": (1, False),
    "filter": (5, False),
    "guard": (1, True),
    "both": (5, True),
}
METHODS = ("legacy", "measured", *ARMS)


def registry(v):
    """Measure all three policies on independent instances at the same indices."""
    streams = []
    events = []
    for policy in ("legacy-v1", "measured-v1", "fresh-v1"):
        model = ZeroCrossingEstimator({"validity_policy": policy})
        values = np.empty(len(v))
        valid = np.empty(len(v), dtype=bool)
        for i, z in enumerate(v):
            sample = model.update(float(z), i / FS)
            values[i], valid[i] = sample.frequency_hz, sample.valid
            if policy == "measured-v1" and model.crossing_sample is not None:
                events.append(
                    dict(
                        index=i,
                        crossing_sample=model.crossing_sample,
                        interval_samples=model.interval_samples,
                        candidate_hz=model.candidate_hz,
                        decision=model.decision,
                        last_fresh_index=model.last_fresh_index,
                        last_measured_crossing_sample=model.last_measured_crossing_sample,
                        age_samples=model.age_samples,
                    ),
                )
        streams.append(Output(values, valid))
    old, measured, raw = streams
    np.testing.assert_array_equal(old.hz, measured.hz)
    np.testing.assert_array_equal(old.hz, raw.hz)
    np.testing.assert_array_equal(measured.valid, np.maximum.accumulate(raw.valid))
    np.testing.assert_array_equal(
        np.flatnonzero(raw.valid),
        [e["index"] for e in events if e["decision"] == "fresh"],
    )
    old.fresh = measured.fresh = raw.valid
    return old, measured, events


def detectors(v):
    traces, ledger = {}, {}
    for key, (window, refractory) in ARMS.items():
        hz, fresh, ledger[key] = rising(v, window, refractory)
        traces[key] = Output(hz, np.maximum.accumulate(fresh), fresh)
    return traces, ledger


def _task(job):
    directory, folder, case, block = job
    v, ref, key, baseline = checked_input(directory, case, block, "zcd")
    old, measured, events = registry(v)
    streams, ledger = detectors(v)
    np.testing.assert_allclose(streams["rising"].hz, baseline, rtol=0, atol=1e-8)
    ledger["registry"] = events
    outputs = dict(legacy=old, measured=measured, **streams)
    rows = score(case, block, key, ref, outputs)
    for row in rows:
        method = row["method"]
        actual = outputs[method]
        log = ledger[method if method in ARMS else "registry"]
        row["rejections"] = sum(
            e["index"] > EVENT and e["decision"] == "rejected" for e in log
        )
        row["repeated_values"] = int((np.diff(actual.hz[EVENT:]) == 0).sum())
        row["first_delivery_ms"] = (
            row["first_valid"] * 1000 / FS if row["first_valid"] is not None else None
        )
        row["legacy_early"] = (
            int((old.valid & ~measured.valid).sum()) if method == "legacy" else None
        )
    file = folder / "traces" / f"{case}-{block:02d}.npz"
    np.savez_compressed(
        file,
        hz=np.stack([s.hz for s in outputs.values()]),
        valid=np.stack([s.valid for s in outputs.values()]),
        fresh=np.stack([s.fresh for s in outputs.values()]),
        events=json.dumps(ledger, allow_nan=False, separators=(",", ":")),
    )
    return rows, dict(file=file.name, sha256=file_sha(file))


def controls():
    """Use clean carrier crossings only where a counterfactual is defined."""
    for case in RECORDS:
        t, v, ref, onset = record(case)
        clean = None if case in ("composite", "near_rank", "noise") else v
        if case in ("decay", "chatter"):
            clean = record("nominal")[1]
        yield case, v, ref, clean, onset
    t, clean, ref, _ = record("nominal")
    early = clean.copy()
    early[2090] *= -1
    yield "early", early, ref, clean, 2090
    jump = np.cos(2 * np.pi * 60 * t + 0.37 + np.deg2rad(91) * (t >= t[SHORT_EVENT]))
    yield "jump91", jump, ref, jump, SHORT_EVENT
    for case in ("burst", "plateau"):
        v = clean.copy()
        if case == "burst":
            v[2115:2121] = [0.02, -0.02, 0.02, -0.02, 0.02, -0.02]
        else:
            v[2115:2121] = 0.0
        yield case, v, ref, clean, 2115
    u = np.maximum(0.0, t - t[SHORT_EVENT])
    for target in (40.1, 79.9, 80.0, 80.1):
        v = np.cos(2 * np.pi * (60 * t + (target - 60) * u) + 0.37)
        truth = np.where(t >= t[SHORT_EVENT], target, 60.0)
        yield f"step_{target:g}", v, truth, v, SHORT_EVENT


def match_events(clean, events, delay):
    """One-to-one nearest detections within five samples of the ideal sign roots."""
    j = np.flatnonzero((clean[:-1] <= 0) & (clean[1:] > 0))
    roots = j + np.abs(clean[j]) / (np.abs(clean[j]) + np.abs(clean[j + 1]))
    detected = np.asarray([e["crossing_sample"] for e in events])
    distances = np.abs(detected[:, None] - delay - roots[None, :])
    choices = sorted(
        (distances[a, b], a, b) for a, b in zip(*np.where(distances <= 5), strict=True)
    )
    assigned = set()
    mapping = {}
    for _, a, b in choices:
        if a not in mapping and b not in assigned:
            mapping[a] = b
            assigned.add(b)
    accepted = [i for i, e in enumerate(events) if e["decision"] != "rejected"]
    correct = [i for i in accepted if i in mapping]
    rejected = sum(
        e["decision"] == "rejected" and i in mapping for i, e in enumerate(events)
    )
    shifts = [float(detected[i] - roots[mapping[i]]) for i in correct]
    return dict(
        expected_crossings=len(roots),
        false_accepts=len(accepted) - len(correct),
        false_rejects=int(rejected),
        missed=len(roots) - len(correct),
        median_shift_samples=float(np.median(shifts)) if shifts else None,
    )


def probe(folder):
    rows = []
    ledger = {}
    for case, v, ref, clean, onset in controls():
        old, measured, events = registry(v)
        outputs, logs = detectors(v)
        ledger[case] = dict(registry=events, **logs)
        for method, stream in dict(legacy=old, measured=measured, **outputs).items():
            fresh = stream.fresh
            valid = stream.valid
            age = freshness(fresh)
            post = slice(SHORT_EVENT + 1, None)
            first = np.flatnonzero(valid)
            updates = np.flatnonzero(fresh)
            log = logs.get(method, events)
            row = dict(
                case=case,
                method=method,
                onset_index=onset,
                first_valid=int(first[0]) if first.size else None,
                first_fresh=int(updates[0]) if updates.size else None,
                initialized_valid=int(np.sum((age < 0) & valid)),
                fresh_n=int(fresh[post].sum()),
                held_n=int((age[post] > 0).sum()),
                max_age_ms=float(age[post].max() / 10) if updates.size else None,
                rejected=sum(e["decision"] == "rejected" for e in log),
                **errors((stream.hz - ref)[post], valid[post]),
            )
            if clean is not None and method in ARMS:
                row.update(match_events(clean, log, (ARMS[method][0] - 1) / 2))
            rows.append(row)
    table(folder / "controls.csv", rows)
    (folder / "events.json").write_text(
        json.dumps(ledger, allow_nan=False),
        encoding="utf8",
    )


def run(directory, folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "traces").mkdir()
    probe(folder)
    rows, checks = [], []
    jobs = ((directory, folder, c, b) for b in range(BLOCKS) for c in PRIMARY)
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=get_context("spawn"),
    ) as pool:
        for trial, stamp in pool.map(_task, jobs, chunksize=5):
            rows.extend(trial)
            checks.append(stamp)
            if len(checks) % 400 == 0:
                print(len(checks), flush=True)
    table(folder / "traces.csv", checks)
    summary = summarize(rows, METHODS, folder)
    summary.update(
        study="253-254-v1",
        events_sha256=file_sha(folder / "events.json"),
        filter_samples=5,
        minimum_period_samples=125,
    )
    seal(folder, summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    run(args.traces, args.output, args.workers)
