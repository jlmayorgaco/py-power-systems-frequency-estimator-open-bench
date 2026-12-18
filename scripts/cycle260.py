"""Exploratory cycle-loss study. Run with python -m scripts.cycle260 --output DIR."""

from __future__ import annotations

import argparse
import csv
from itertools import pairwise
import json
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

METHODS = ("raw", "mean5", "spacing", "mean5_spacing", "alternating260")
LIMIT = 80.0


class CrossingStream:
    """Causal sample stream. alternating260 uses both crossing polarities."""

    def __init__(self, method, fs):
        if method not in METHODS or fs <= 0:
            raise ValueError("invalid method or sample rate")
        self.method, self.fs = method, fs
        self.reset()

    def reset(self):
        self.i = -1
        self.buf = []
        self.prev = self.anchor = self.last_cross = self.last_half = None
        self.last_fresh = self.value = None
        self.valid = False
        self.events = []

    def update(self, x):
        if not np.isfinite(x):
            raise ValueError("finite samples required")
        self.i += 1
        i = self.i
        self.buf.append(float(x))
        width = 5 if self.method in ("mean5", "mean5_spacing") else 1
        self.buf = self.buf[-width:]
        fresh = False
        if len(self.buf) < width:
            return self.value, self.valid, fresh
        z = sum(self.buf) / width
        p, self.prev = self.prev, z
        both = self.method == "alternating260"
        crossing = p is not None and ((p <= 0 < z) or (both and p >= 0 > z))
        if crossing and abs(z - p) > 1e-15:
            t = i - 1 - p / (z - p)
            candidate = None
            decision = "anchor"
            if both:
                half = None if self.last_cross is None else t - self.last_cross
                if half is not None and self.last_half is not None:
                    period = half + self.last_half
                    candidate = self.fs / period
                    consistent = abs(half - self.last_half) <= 0.12 * period / 2
                    if consistent and candidate <= LIMIT + 1e-8:
                        decision = "fresh"
                    else:
                        decision = "rejected"
                        self.valid = False
                self.last_cross, self.last_half = t, half
            else:
                interval = None if self.anchor is None else t - self.anchor
                if interval is not None:
                    candidate = self.fs / interval
                    guarded = self.method in ("spacing", "mean5_spacing")
                    decision = (
                        "rejected"
                        if guarded and interval < self.fs / LIMIT - 1e-9
                        else "fresh"
                    )
                if decision != "rejected":
                    self.anchor = t
            if decision == "fresh":
                self.value, self.valid, fresh = candidate, True, True
                self.last_fresh = i
            self.events.append(
                dict(
                    index=i,
                    crossing_sample=t,
                    polarity="up" if z > p else "down",
                    candidate_hz=candidate,
                    decision=decision,
                    age_samples=(
                        None if self.last_fresh is None else i - self.last_fresh
                    ),
                    decision_delay_samples=i - t,
                ),
            )
        if (
            both
            and self.last_fresh is not None
            and self.value is not None
            and i - self.last_fresh > 1.5 * self.fs / self.value
        ):
            self.valid = False
        return self.value, self.valid, fresh

    def block(self, values):
        return [self.update(x) for x in values]


def signal(case, fs, nominal, duration=0.45):
    """Continuous phase in cycles, with explicit breakpoints and independent root oracle."""
    onset = 0.20
    t = np.arange(round(duration * fs)) / fs
    target = float(case.split(":")[1]) if ":" in case else nominal
    kind = case.split(":")[0]
    base = 90.0 if kind in ("down", "downramp") else nominal
    slope = (target - base) / 0.10 if kind in ("ramp", "downramp") else 0.0

    def phase(s, side=1):
        u = max(0.0, s - onset)
        if kind in ("ramp", "downramp"):
            q = base * s + slope * (min(u, 0.10) ** 2 / 2 + max(0.0, u - 0.10) * 0.10)
        elif kind in ("step", "down"):
            q = base * s + (target - base) * u
        else:
            q = base * s
        jump = (
            91 / 360 if kind == "jump91" else -91 / 360 if kind == "jumpminus91" else 0
        )
        return (
            q + 0.37 / (2 * np.pi) + (jump if s > onset or (s == onset and side) else 0)
        )

    def wave(s, side=1):
        q = phase(s, side)
        return np.sin(2 * np.pi * q) + (
            0.65 * np.sin(np.pi * q) if kind == "subharmonic" else 0.0
        )

    v = np.array([wave(s) for s in t])
    roots = []
    breaks = [0.0, onset, onset + 0.10, duration]
    # Continuous pieces, bracket all roots on a fine phase-independent time grid.
    for a, b in pairwise(breaks):
        grid = np.linspace(a, b, 1001)
        vals = [wave(s, side=0 if s == b else 1) for s in grid]
        for j in range(len(grid) - 1):
            if vals[j] * vals[j + 1] < 0:
                root = brentq(
                    lambda s, b=b: wave(s, side=0 if s == b else 1),
                    grid[j],
                    grid[j + 1],
                )
                roots.append((root * fs, "up" if vals[j] < 0 else "down"))
    k = round(onset * fs)
    if kind == "glitch2090":
        v[round(0.2090 * fs)] *= -1
    elif kind == "glitch2117":
        v[round(0.2117 * fs)] *= -1
    elif kind == "burst":
        v[k : k + 6] *= -1
    elif kind == "plateau":
        v[k : k + 6] = 0
    elif kind == "missed":
        # Sample-and-hold on dropped samples, retaining the input clock.
        v[k : k + 35] = v[k - 1]
    ref = np.full_like(t, base)
    if kind in ("step", "down"):
        ref[t >= onset] = target
    if kind in ("ramp", "downramp"):
        ref += slope * np.clip(t - onset, 0, 0.10)
    return v, ref, roots, k


def score(events, trace, roots, ref, fs, method, onset):
    """Match like-polarity events to independent continuous waveform roots."""
    delay = 2 if method in ("mean5", "mean5_spacing") else 0
    eligible = [
        e for e in events if method == "alternating260" or e["polarity"] == "up"
    ]
    expected = [
        (r, pol) for r, pol in roots if method == "alternating260" or pol == "up"
    ]
    pairs = sorted(
        (abs(e["crossing_sample"] - delay - r), j, k)
        for j, e in enumerate(eligible)
        for k, (r, pol) in enumerate(expected)
        if e["polarity"] == pol and abs(e["crossing_sample"] - delay - r) <= 5
    )
    matched, used = {}, set()
    for _, j, k in pairs:
        if j not in matched and k not in used:
            matched[j] = k
            used.add(k)
    accepted = [j for j, e in enumerate(eligible) if e["decision"] == "fresh"]
    correct = [j for j in accepted if j in matched]
    shifts = [
        abs(eligible[j]["crossing_sample"] - expected[matched[j]][0]) for j in correct
    ]
    hz = np.array([np.nan if x[0] is None or not x[1] else x[0] for x in trace])
    fresh = np.array([x[2] for x in trace])
    valid = np.isfinite(hz)
    age = np.full(len(hz), -1)
    last = -1
    for i, f in enumerate(fresh):
        if f:
            last = i
        if last >= 0:
            age[i] = i - last
    post = np.arange(len(hz)) >= onset
    recovered = np.flatnonzero(post & fresh & valid & (np.abs(hz - ref) < 0.5))
    return hz, dict(
        false_accepts=len(accepted) - len(correct),
        false_rejections=sum(eligible[j]["decision"] == "rejected" for j in matched),
        misses=len(expected) - len(correct),
        max_abs_displacement_samples=max(shifts, default=None),
        held_ms=float(np.sum(post & valid & (age > 0)) * 1000 / fs),
        missing_ms=float(np.sum(post & ~valid) * 1000 / fs),
        recovery_ms=(
            None if not len(recovered) else float((recovered[0] - onset) * 1000 / fs)
        ),
    )


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    cases = [
        "steady",
        "step:40.05",
        "step:79.9",
        "step:80",
        "step:80.1",
        "step:90",
        "down:79.9",
        "down:80",
        "down:80.1",
        "downramp:79.9",
        "downramp:80.1",
        "ramp:79.9",
        "ramp:80",
        "ramp:80.1",
        "ramp:40.05",
        "jump91",
        "jumpminus91",
        "glitch2090",
        "glitch2117",
        "burst",
        "plateau",
        "missed",
        "subharmonic",
    ]
    rows, logs = [], {}
    for fs in (10000, 12000):
        for nominal in (50, 60):
            for case in cases:
                v, ref, roots, onset = signal(case, fs, nominal)
                streams = {}
                for method in METHODS:
                    model = CrossingStream(method, fs)
                    trace = model.block(v)
                    hz, stats = score(
                        model.events,
                        trace,
                        roots,
                        ref,
                        fs,
                        method,
                        onset,
                    )
                    streams[method] = hz
                    key = f"{fs}/{nominal}/{case}/{method}"
                    logs[key] = model.events
                    valid = np.isfinite(hz) & (np.arange(len(v)) >= onset)
                    err = (
                        float(np.sqrt(np.mean((hz[valid] - ref[valid]) ** 2)))
                        if valid.any()
                        else None
                    )
                    rows.append(
                        dict(
                            fs=fs,
                            nominal=nominal,
                            case=case,
                            method=method,
                            rmse_hz=err,
                            **stats,
                        ),
                    )
                for row in rows[-len(METHODS) :]:
                    hz = streams[row["method"]]
                    base = streams["raw"]
                    common = (
                        np.isfinite(hz)
                        & np.isfinite(base)
                        & (np.arange(len(v)) >= onset)
                    )
                    row["common_n"] = int(common.sum())
                    row["paired_rmse_delta_hz"] = (
                        float(
                            np.sqrt(np.mean((hz[common] - ref[common]) ** 2))
                            - np.sqrt(np.mean((base[common] - ref[common]) ** 2)),
                        )
                        if common.any()
                        else None
                    )
    with (out / "scores.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (out / "events.json").write_text(json.dumps(logs, allow_nan=False), encoding="utf8")
    from scripts.crossing_study import controls, detectors, registry

    legacy = {}
    for name, v, _, _, _ in controls():
        _, _, reg = registry(v)
        _, logs254 = detectors(v)
        legacy[name] = dict(registry=reg, **logs254)
    (out / "controls253_254.json").write_text(
        json.dumps(legacy, allow_nan=False),
        encoding="utf8",
    )
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 4))
    v, ref, roots, onset = signal("step:80.1", 10000, 60)
    ax.plot(np.arange(len(v)) / 10, ref, "k--", label="reference")
    for method in METHODS:
        trace = CrossingStream(method, 10000).block(v)
        ax.plot(
            np.arange(len(v)) / 10,
            [x[0] if x[1] else np.nan for x in trace],
            label=method,
        )
    ax.set(xlim=(185, 280), xlabel="Time (ms)", ylabel="Frequency (Hz)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "boundary.png")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
