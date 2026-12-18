"""Controlled fixed-lambda AR(2) replay for issue 255."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
from pathlib import Path
import platform
import sys
import time

import numpy as np

FS = 10000
EVENT = 2000
BRANCH = 2001
N = 4001
BLOB = "4e5c7c6284f9fb5e6c66421390845c832c329638"
SOURCES = {
    "estimators": ("__init__.py", "7eac5364d304727fe8cfddd510c577a0f8365074"),
    "estimators.base": ("base.py", "2ab775b7e855c15fc64fd765194edf7dc2bbc792"),
    "estimators.common": ("common.py", "b399b6a5ce5dcae1ea319f601e739a83c2659abe"),
    "estimators.rls": ("rls.py", BLOB),
}
REV = "1f0a249989574fd7be402192597ed5a9b46ab220"
CASES = (
    "tone",
    "phase",
    "sag",
    "dc",
    "ramp",
    "fast_up",
    "fast_down",
    "step",
    "composite",
    "historical",
)
CHECKS = (1999, 2000, 2001, 2106, 4000)


def fixture(case, noisy):
    if case not in CASES:
        raise ValueError(case)
    t = np.arange(N) / FS
    u = np.maximum(0.0, t - t[EVENT])
    rates = {
        "ramp": -2,
        "composite": -2,
        "historical": -2,
        "fast_up": 20,
        "fast_down": -20,
    }
    rate = rates.get(case, 0)
    ref = 60 + rate * u
    phase = 2 * np.pi * 60 * t + 0.37
    phase += np.pi * rate * u**2
    if case in ("phase", "composite", "historical"):
        phase[EVENT:] += np.pi / 4
    if case == "step":
        ref[EVENT:] += 1
        phase += 2 * np.pi * u
    v = np.cos(phase)
    if case in ("sag", "composite", "historical"):
        v[EVENT:] *= 0.75
    if case in ("dc", "composite", "historical"):
        v[EVENT:] += 0.15 * np.exp(-u[EVENT:] / 0.03)
    noise = np.random.Generator(np.random.PCG64(22401)).standard_normal(N) * (
        0.01 / np.sqrt(2.0)
    )
    if noisy:
        v[:EVENT] += noise[:EVENT]
    if case == "historical":
        v[EVENT:] += noise[EVENT:]
    return t, v, ref


def project(a, b, floor):
    radius = min(1.0, max(floor, math.sqrt(-min(b, -1e-12))))
    limit = 2 * radius * 0.999999
    return np.array([min(limit, max(-limit, a)), -(radius * radius)])


def poles(theta):
    a, b = theta
    disc = a * a + 4 * b
    if disc >= 0:
        return (
            0.0,
            math.nan,
            max(abs((a + math.sqrt(disc)) / 2), abs((a - math.sqrt(disc)) / 2)),
        )
    radius = math.sqrt(-b)
    return 1.0, math.acos(min(1.0, max(-1.0, a / (2 * radius)))), radius


def batch_reference(x, y, lam, initial):
    """Independent weighted least squares with the aged initial prior."""
    n = len(y)
    weights = lam ** (np.arange(n - 1, -1, -1) / 2)
    prior = math.sqrt(100 * lam**n)
    design = np.vstack((x * weights[:, None], np.eye(2) * prior))
    target = np.r_[y * weights, initial * prior]
    return np.linalg.lstsq(design, target, rcond=None)[0], float(np.linalg.cond(design))


def replay(v, intervention="baseline", timing="whole"):
    if intervention not in ("baseline", "lambda", "radius", "feedback"):
        raise ValueError(f"Unknown intervention {intervention}")
    if timing not in ("single", "persistent", "whole"):
        raise ValueError(f"Unknown timing {timing}")
    theta = np.array([2 * math.cos(2 * math.pi * 60 / FS), -1.0])
    initial = theta.copy()
    p = np.eye(2) * 0.01
    out = 60.0
    # columns: pre theta(2), pre P(4), update theta(2), post theta(2),
    # post P(4), denominator, raw class/angle/radius, post class/angle/radius,
    # instantaneous projected Hz, smoothed Hz, condition(P)
    rows = np.empty((len(v), 24))
    refs = []
    xhist = np.zeros((len(v), 2))
    for i, z in enumerate(v):
        active = (
            timing == "whole"
            or (timing == "persistent" and i >= BRANCH)
            or (timing == "single" and i == BRANCH)
        )
        lam = 1.0 if active and intervention == "lambda" else 0.995
        floor = 0.01 if active and intervention == "radius" else 0.95
        feedback = not (active and intervention == "feedback")
        x = np.array([v[i - 1] if i else 0.0, v[i - 2] if i >= 2 else 0.0])
        xhist[i] = x
        pre = theta.copy()
        oldp = p.copy()
        px = p @ x
        den = max(1e-12, lam + float(x @ px))
        raw = theta + (px / den) * (z - float(x @ theta))
        projected = project(*raw, floor)
        theta = projected if feedback else raw.copy()
        p = (p - np.outer(px / den, px)) / lam
        p = (p + p.T) / 2
        p[0, 0] = max(p[0, 0], 1e-12)
        p[1, 1] = max(p[1, 1], 1e-12)
        pc, angle, radius = poles(projected)
        hz = angle * FS / (2 * math.pi)
        out = 0.97 * out + 0.03 * hz
        rows[i] = [
            *pre,
            *oldp.flat,
            *raw,
            *theta,
            *p.flat,
            den,
            *poles(raw),
            pc,
            angle,
            radius,
            hz,
            out,
            np.linalg.cond(p),
        ]
        if i in CHECKS and intervention == "feedback" and timing == "whole":
            ref, cond = batch_reference(xhist[: i + 1], v[: i + 1], 0.995, initial)
            refs.append(
                dict(
                    index=i,
                    coefficient_error=float(np.max(np.abs(theta - ref))),
                    design_condition=cond,
                ),
            )
    return rows, refs


def historical(source, t, v):
    for name, (filename, expected) in SOURCES.items():
        file = source / "estimators" / filename
        data = file.read_bytes()
        blob = hashlib.sha1(
            b"blob " + str(len(data)).encode() + b"\0" + data,
        ).hexdigest()
        if blob != expected:
            raise ValueError(f"P03 {filename} does not match the pinned Git blob")
        if (
            name in sys.modules
            and Path(sys.modules[name].__file__).resolve() != file.resolve()
        ):
            raise ValueError(f"Cached module {name} has an unexpected source path")
    sys.path.insert(0, str(source.resolve()))
    try:
        module = importlib.import_module("estimators.rls")
        if Path(module.__file__).resolve() != file.resolve():
            raise ValueError("Cached historical module has an unexpected source path")
        cls = module.RLS_Estimator
        return cls().estimate(t.copy(), v.copy())
    finally:
        sys.path.pop(0)


def common_support(arms):
    if not arms:
        raise ValueError("No arms supplied")
    mask = np.logical_and.reduce([np.isfinite(r[:, 22]) for r in arms.values()])
    if not mask.any():
        raise ValueError("No common finite output support")
    return mask


def metrics(rows, ref, mask):
    hz = rows[:, 22]
    keep = mask & np.isfinite(hz) & np.isfinite(ref)
    err = np.abs(hz[keep] - ref[keep])
    return dict(
        slots=int(mask.sum()),
        usable=int(keep.sum()),
        missing_ms=float((mask.sum() - keep.sum()) * 1000 / FS),
        p95_hz=float(np.percentile(err, 95)) if len(err) else None,
        peak_hz=float(err.max()) if len(err) else None,
    )


def run(source, output):
    started = time.perf_counter()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(
        revision=REV,
        rls_blob=BLOB,
        source_blobs={file: blob for file, blob in SOURCES.values()},
        study_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        python=platform.python_version(),
        numpy=np.__version__,
        fs_hz=FS,
        event=EVENT,
        branch=BRANCH,
        columns=[
            "pre_a1",
            "pre_a2",
            "pre_p00",
            "pre_p01",
            "pre_p10",
            "pre_p11",
            "raw_a1",
            "raw_a2",
            "state_a1",
            "state_a2",
            "p00",
            "p01",
            "p10",
            "p11",
            "denominator",
            "raw_complex",
            "raw_angle",
            "raw_radius",
            "projected_complex",
            "projected_angle",
            "projected_radius",
            "instant_hz",
            "smooth_hz",
            "condition_p",
        ],
        cases={},
    )
    for case in CASES:
        for noisy in (True,) if case == "historical" else (False, True):
            t, v, ref = fixture(case, noisy)
            baseline, _ = replay(v)
            actual = historical(source, t, v)
            np.testing.assert_allclose(baseline[:, 22], actual, rtol=0, atol=1e-6)
            if (
                case == "historical"
                and noisy
                and abs(actual[2106] - 1161.186126) > 1e-5
            ):
                raise AssertionError(f"Historical composite mismatch: {actual[2106]}")
            arrays = dict(
                time_s=t,
                voltage_pu=v,
                reference_hz=ref,
                historical_hz=actual,
                baseline=baseline,
            )
            arrays["input_sha256"] = np.array(
                hashlib.sha256(t.tobytes() + v.tobytes()).hexdigest(),
            )
            summaries = {}
            arms = {"baseline": baseline}
            for intervention in ("lambda", "radius", "feedback"):
                for timing in ("single", "persistent", "whole"):
                    key = intervention + "_" + timing
                    rows, refs = replay(v, intervention, timing)
                    np.testing.assert_array_equal(rows[0, :6], baseline[0, :6])
                    if timing != "whole":
                        np.testing.assert_array_equal(rows[:BRANCH], baseline[:BRANCH])
                        np.testing.assert_array_equal(
                            rows[BRANCH, :6],
                            baseline[BRANCH, :6],
                        )
                    arrays[key] = rows
                    arms[key] = rows
                    if refs:
                        summaries[key + "_batch"] = refs
            common = common_support(arms)
            if not common[BRANCH:].any():
                raise ValueError("No common post-branch output support")
            arrays["common_mask"] = common
            arrays["raw_common_mask"] = np.logical_and.reduce(
                [np.isfinite(r[:, 16]) for r in arms.values()],
            )
            post = np.arange(N) >= BRANCH
            for key, rows in arms.items():
                raw_hz = rows[:, 16] * FS / (2 * np.pi)
                arrays[key + "_raw_valid"] = np.isfinite(raw_hz)
                summaries[key] = dict(
                    raw_missing_ms=float(
                        np.sum(~np.isfinite(raw_hz[BRANCH:])) * 1000 / FS,
                    ),
                    probe_hz=float(rows[2106, 22]),
                    raw_real_post=int(np.sum(rows[BRANCH:, 15] == 0)),
                    min_den=float(rows[:, 14].min()),
                    max_condition=float(rows[:, 23].max()),
                    own=metrics(rows, ref, post),
                    common=metrics(rows, ref, post & common),
                )
            name = case + ("_noisy" if noisy else "_clean")
            np.savez_compressed(output / (name + ".npz"), **arrays)
            report["cases"][name] = summaries
    report["elapsed_s"] = time.perf_counter() - started
    (output / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Pinned P03 src directory",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New output directory",
    )
    args = parser.parse_args()
    run(args.source, args.output)
