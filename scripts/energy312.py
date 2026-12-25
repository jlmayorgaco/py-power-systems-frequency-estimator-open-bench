"""Evidence for docs/next/ENERGIA312.md: the "explained-refill-v2" rule of #312.

The rule failed its confirmation, so the package does not offer it. This file
holds the only implementation: ``Explained`` wraps an "in-band-v1" estimator and
withdraws samples from its mask.

The records, the threshold grid, the selection rule and the criteria come from
docs/next/protocols/energy312-v2.json. The first protocol, energy312.json, found
no threshold. Both were pushed before their records were generated.

``calibrate DIR`` tabulates the reject and keep records over the threshold grid
and prints the selected threshold. ``first DIR`` repeats the failed calibration
of the first protocol and prints the errors behind it. ``confirm DIR`` applies the committed policy to
the confirmation records and prints each criterion. ``secondary DIR`` writes
the descriptive tables, among them ``revision``, a post-hoc trial with fresh seeds
and with the mean removed, and a sweep of the threshold over the confirmation
records that was made after the confirmation and selects nothing. ``check DIR``
recalculates every table.
"""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import partial
import itertools
import json
import math
import os
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
from scripts import validity304
from scripts.validity304 import CORRECTIONS, describe, formatted, settings, stream

from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.registry import EstimatorRegistry

ROOT = Path(__file__).resolve().parents[1]
FIRST, PROTOCOL = (
    json.loads((ROOT / "docs/next/protocols" / name).read_text(encoding="utf-8"))
    for name in ("energy312.json", "energy312-v2.json")
)
FS = 10_000.0
NOMINAL_HZ = 60.0
BAND_HZ = (40.0, 80.0)
OLD, NEW = "in-band-v1", PROTOCOL["policy"]
GRID = tuple(PROTOCOL["threshold_grid"])
MAX_REJECT = 0.01
MIN_KEEP = 0.95
# Selected on the calibration records of energy312-v2.json: one grid step above
# the smallest value that rejects every record without a tone.
MIN_EXPLAINED_RATIO = 0.2
GAP_TOLERANCE_HZ = 1e-6

Array = np.ndarray[Any, Any]
Row = dict[str, Any]
CONFIGURATIONS: list[tuple[str, Row]] = [
    (method, option)
    for method, correction in CORRECTIONS.items()
    for option in ({}, correction)
]


def explained_ratio(
    samples: deque[float] | Array,
    frequency_hz: float,
    fs_hz: float,
    window: Array | None = None,
) -> float:
    """Return the share of the window energy that one tone explains.

    Least-squares fit of a cosine and a sine at ``frequency_hz``, all multiplied
    by ``window`` (rectangular if None). The mean is not removed, so an offset
    counts as unexplained energy. Scaling by the largest magnitude makes the
    result independent of the voltage unit. Silent or non-finite input gives 0.
    """
    y = np.asarray(samples, dtype=float)
    peak = float(np.max(np.abs(y)))
    if not 0.0 < peak < math.inf:
        return 0.0
    phase = 2.0 * np.pi * frequency_hz / fs_hz * np.arange(len(y))
    y, cos, sin = y / peak, np.cos(phase), np.sin(phase)
    if window is not None:
        y, cos, sin = y * window, cos * window, sin * window
    cc, ss, cs = float(cos @ cos), float(sin @ sin), float(cos @ sin)
    c, s, total = float(y @ cos), float(y @ sin), float(y @ y)
    gram = (cc * ss - cs * cs) * total
    if not gram > 0.0:
        return 0.0
    return (ss * c * c - 2.0 * cs * c * s + cc * s * s) / gram


class Refill:
    """Count usable samples since the last dropout.

    ``support`` is the number of samples that one estimate depends on. A
    non-finite sample, or a run of ``window`` identical samples, empties it.
    """

    def __init__(self, window: int, support: int) -> None:
        self._window = window
        self._support = support
        self._last = math.nan
        self._equal = 0
        self._usable = 0

    def push(self, voltage: float) -> bool:
        """Count one sample and return whether the support is full again."""
        self._equal = self._equal + 1 if voltage == self._last else 1
        self._last = voltage
        if math.isfinite(voltage) and self._equal < self._window:
            self._usable += 1
        else:
            self._usable = 0
        return self._usable >= self._support


class Explained:
    """Apply "explained-refill-v2" to the mask of an "in-band-v1" estimator.

    The frequency is the one that the estimator delivers. ``in_band`` keeps the
    mask of the estimator and ``ratio`` the last explained-energy ratio.
    """

    def __init__(
        self,
        method: str,
        config: Row,
        threshold: float | None = None,
        remove_mean: bool = False,
    ) -> None:
        self._remove_mean = remove_mean  # only for the post-hoc trial
        self._method = method
        self._inner = build(method, config, OLD)
        self._config = self._inner._config  # read by trace_support of #314
        self._window = window_length(method, config)
        self._support = support_length(method, config)
        self._hann = np.hanning(self._window)
        self._threshold = MIN_EXPLAINED_RATIO if threshold is None else threshold
        self.reset()

    def reset(self) -> None:
        self._inner.reset()
        self._refill = Refill(self._window, self._support)
        self._held = False
        self._count = 0
        self.ratio = 0.0
        self.in_band = False

    def _samples(self) -> deque[float] | None:
        """Return the analysed window if the last sample completed a frame."""
        inner = self._inner
        if self._method == "RDFT":
            return inner._buf
        if self._method == "WLS":
            full = len(inner._buf) == self._window and inner._hop_cnt == 0
            return inner._buf if full else None
        # FFTPeak restarts its frame grid after a non-finite sample.
        count = inner._count if self._method == "FFTPeak" else self._count
        done = count - self._window
        return inner._samples if done >= 0 and done % (self._window // 2) == 0 else None

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        output = self._inner.update(voltage, timestamp)
        self.in_band = output.valid
        self._count += 1
        refilled = self._refill.push(float(voltage))
        samples = self._samples()
        if samples is not None:
            self._held = output.valid
            if output.valid:
                window = self._hann if self._method in ("IpDFT", "FFTPeak") else None
                if self._remove_mean:
                    samples = np.asarray(samples) - np.mean(samples)
                self.ratio = explained_ratio(samples, output.frequency_hz, FS, window)
                self._held = self.ratio >= self._threshold
        if not refilled:
            self._held = False
        return EstimatorOutput(output.frequency_hz, valid=self._held and output.valid)


def build(method: str, config: Row, policy: str) -> Any:
    if policy == NEW:
        return Explained(method, config)
    base = settings(method, NOMINAL_HZ, config)
    return EstimatorRegistry.build(method, {**base, "validity_policy": policy})


def window_length(method: str, config: Row) -> int:
    """Return N, the number of samples in the analysed window."""
    estimator = build(method, config, OLD)
    latency = int(estimator.structural_latency_samples())
    return latency + 1 if method in ("IpDFT", "FFTPeak") else latency


def support_length(method: str, config: Row) -> int:
    """Return L, the number of samples that one estimate depends on."""
    n = window_length(method, config)
    return n + int(config.get("phase_avg", 8)) if method == "RDFT" else n


def half_bin_hz(method: str, config: Row) -> float:
    """Return fs/(2N), the largest error of a sample worth keeping."""
    return FS / (2 * window_length(method, config))


def resolvable(hz: float, window: int) -> bool:
    """Return whether an outside tone is at least one bin away from the band."""
    return max(BAND_HZ[0] - hz, hz - BAND_HZ[1]) >= FS / window


def tone(hz: float, samples: int, phase: float) -> Array:
    return np.sin(2 * np.pi * hz * np.arange(samples) / FS + phase)


def noise(rng: np.random.Generator, samples: int, snr_db: float) -> Array:
    """White noise for a tone of unit amplitude."""
    return np.sqrt(0.5) * 10 ** (-snr_db / 20) * rng.standard_normal(samples)


def no_tone(kind: str, n: int, rng: np.random.Generator) -> Array:
    """Return one reject record that is not a stationary tone."""
    index = np.arange(n)
    if kind == "ulp_steps":
        return np.where(index % 97 == 0, np.nextafter(1.0, 2.0), 1.0)
    if kind == "small_steps":
        return np.where(index % 97 == 0, 1.0 + 1e-4, 1.0)
    if kind == "decay":
        return np.exp(-index / 300.0)
    if kind == "ramp":
        return index / FS
    if kind == "white_noise":
        return rng.standard_normal(n)
    if kind == "ar1_noise":
        drive, out, last = rng.standard_normal(n), np.empty(n), 0.0
        for i, value in enumerate(drive):
            last = 0.95 * last + value
            out[i] = last
        return out
    if kind == "random_walk":
        return np.cumsum(rng.standard_normal(n))
    if kind == "random_levels":
        lengths = rng.integers(200, 801, size=n // 200 + 1)
        return np.repeat(rng.standard_normal(lengths.size), lengths)[:n]
    if kind == "impulses":
        return np.where(rng.random(n) < 0.01, rng.standard_normal(n), 0.0)
    if kind == "slow_decay":
        tau = np.exp(rng.uniform(np.log(100.0), np.log(3000.0)))
        return np.exp(-index / tau)
    if kind == "outside_chirp":
        time, rate = index / FS, (400.0 - 130.0) / (n / FS)
        phase = rng.uniform(0, 2 * np.pi)
        return np.sin(2 * np.pi * (130.0 * time + 0.5 * rate * time**2) + phase)
    raise ValueError(f"Unknown record: {kind}")


def with_tone(kind: str, hz: float, snr_db: float, n: int, rng: Any) -> Array:
    """Return one keep record."""
    voltage = tone(hz, n, rng.uniform(0, 2 * np.pi))
    if kind == "harmonics":
        for order, level in ((3, 0.05), (5, 0.04), (7, 0.03)):
            voltage = voltage + level * tone(order * hz, n, rng.uniform(0, 2 * np.pi))
    elif kind == "small_offset":
        voltage = voltage + 0.05
    elif kind != "noisy_tone":
        raise ValueError(f"Unknown record: {kind}")
    return voltage + noise(rng, n, snr_db)


def records(spec: Row) -> list[tuple[str, str, dict[str, float], Array]]:
    """Return (role, class, attributes, voltage) for every record of a stage."""
    n = spec["samples"]
    found = []
    roles = [("reject", c) for c in spec["reject"]] + [
        ("keep", c) for c in spec["keep"]
    ]
    for index, (role, entry) in enumerate(roles):
        kind = entry["class"]
        cases = itertools.product(
            entry.get("frequencies_hz", [None]),
            entry.get("snr_db", [40]),
            range(entry["repetitions"]),
        )
        for repetition, (hz, snr_db, _) in enumerate(cases):
            rng = np.random.default_rng([spec["seed"], index, repetition])
            about: dict[str, float] = {}
            if role == "keep":
                about = {"hz": hz, "snr_db": snr_db}
                voltage = with_tone(kind, hz, snr_db, n, rng)
            elif kind == "outside_tone":
                about = {"hz": hz}
                voltage = tone(hz, n, rng.uniform(0, 2 * np.pi))
            else:
                voltage = no_tone(kind, n, rng)
            found.append((role, kind, about, voltage))
    return found


class Masks(NamedTuple):
    """Frequency, both masks and the ratio held at each sample of one trace."""

    hz: Array
    old: Array
    new: Array
    ratio: Array


def masks(
    method: str,
    config: Row,
    voltage: Array,
    threshold: float | None = None,
    remove_mean: bool = False,
) -> Masks:
    estimator = Explained(method, config, threshold, remove_mean)
    n = len(voltage)
    out = Masks(np.empty(n), np.empty(n, bool), np.empty(n, bool), np.empty(n))
    for i, value in enumerate(voltage):
        output = estimator.update(float(value), i / FS)
        out.hz[i], out.new[i] = output.frequency_hz, output.valid
        out.old[i], out.ratio[i] = estimator.in_band, estimator.ratio
    return out


Record = tuple[str, str, dict[str, float], Array]


def _measure(task: tuple[str, Row, Record], first: int, sweep: bool) -> Row | None:
    method, config, (role, kind, about, voltage) = task
    window = window_length(method, config)
    if kind == "outside_tone" and not resolvable(about["hz"], window):
        return None
    threshold = 0.0 if sweep else None
    hz, old, new, ratio = masks(method, config, voltage, threshold)
    # Reject records have no reference, so none of their samples is accurate.
    reference = about["hz"] if role == "keep" else np.nan
    error = np.abs(hz - reference)
    accurate = old & (error <= half_bin_hz(method, config))
    row: Row = {
        "method": method,
        "options": describe(config),
        "role": role,
        "class": kind,
        "snr_db": about.get("snr_db"),
        "scored": len(voltage) - first,
        "old": int(np.sum(old[first:])),
        "accurate_old": int(np.sum(accurate[first:])),
    }
    if sweep:
        kept = ratio[first:][new[first:]]
        good = ratio[first:][(new & accurate)[first:]]
        row["ratios"], row["errors"] = kept, error[first:][new[first:]]
        row["new"] = [int(np.sum(kept >= t)) for t in GRID]
        row["accurate_new"] = [int(np.sum(good >= t)) for t in GRID]
    else:
        row["new"] = int(np.sum(new[first:]))
        row["accurate_new"] = int(np.sum((new & accurate)[first:]))
    return row


def measure(spec: Row, jobs: int, sweep: bool) -> list[Row]:
    tasks = [
        (method, config, record)
        for method, config in CONFIGURATIONS
        for record in records(spec)
    ]
    work = partial(_measure, first=spec["scored_from"], sweep=sweep)
    with ProcessPoolExecutor(jobs) as pool:
        return [r for r in pool.map(work, tasks, chunksize=8) if r is not None]


def grouped(rows: list[Row], *keys: str) -> list[tuple[tuple[Any, ...], list[Row]]]:
    groups: dict[tuple[Any, ...], list[Row]] = {}
    for row in rows:
        groups.setdefault(tuple(row[k] for k in keys), []).append(row)
    return list(groups.items())


def calibration_table(rows_in: list[Row]) -> list[Row]:
    """One row per configuration, class and SNR, over the threshold grid.

    ``at_T`` is the valid fraction for reject records and the retained coverage
    for keep records. ``accurate_at_T`` is the retained accurate coverage.
    """
    table = []
    keys = ("method", "options", "role", "class", "snr_db")
    for key, rows in grouped(rows_in, *keys):
        ratios = np.concatenate([r["ratios"] for r in rows])
        scored, old = (sum(r[k] for r in rows) for k in ("scored", "old"))
        kept = np.sum([r["new"] for r in rows], axis=0)
        accurate = sum(r["accurate_old"] for r in rows)
        good = np.sum([r["accurate_new"] for r in rows], axis=0)
        base = scored if key[2] == "reject" else old
        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "records": len(rows),
                "scored": scored,
                "valid_in_band": old,
                "valid_refilled": ratios.size,
                "min_ratio": float(ratios.min()) if ratios.size else None,
                "max_ratio": float(ratios.max()) if ratios.size else None,
                **{f"at_{t}": float(k / base) for t, k in zip(GRID, kept, strict=True)},
                "accurate_in_band": accurate,
                **{
                    f"accurate_at_{t}": float(k / accurate) if accurate else None
                    for t, k in zip(GRID, good, strict=True)
                },
            },
        )
    return table


def select(table: list[Row], first: bool = False) -> tuple[float | None, list[str]]:
    """Apply the registered selection of the second (or first) protocol."""
    base, column = (
        ("valid_in_band", "at") if first else ("accurate_in_band", "accurate_at")
    )
    text = []
    clean = [
        t
        for t in GRID
        if all(float(r[f"at_{t}"]) == 0.0 for r in table if r["role"] == "reject")
    ]
    text.append(f"thresholds that reject every record: {clean}")
    if not clean or clean[0] == GRID[-1]:
        return None, [*text, "no threshold satisfies steps 1 and 2"]
    chosen = GRID[GRID.index(clean[0]) + 1]
    keep = [r for r in table if r["role"] == "keep"]
    worst = 1.0
    for key, rows in grouped(keep, "method", "options"):
        old = sum(int(r[base]) for r in rows)
        kept = sum(float(r[f"{column}_{chosen}"]) * int(r[base]) for r in rows)
        text.append(f"{' '.join(key)}: retained {kept / old:.4f} at {chosen}")
        worst = min(worst, kept / old)
    return (chosen if worst >= MIN_KEEP else None), text


def confirmation_table(jobs: int) -> list[Row]:
    table = []
    keys = ("method", "options", "role", "class")
    for key, rows in grouped(measure(PROTOCOL["confirmation"], jobs, False), *keys):
        scored, old, new = (sum(r[k] for r in rows) for k in ("scored", "old", "new"))
        good, kept = (sum(r[k] for r in rows) for k in ("accurate_old", "accurate_new"))
        reject = key[2] == "reject"
        value = new / scored if reject else kept / good
        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "records": len(rows),
                "coverage_in_band": old / scored,
                "coverage_new": new / scored,
                "retained": new / old if old else None,
                "statistic": value,
                "limit": MAX_REJECT if reject else MIN_KEEP,
                "passed": value <= MAX_REJECT if reject else value >= MIN_KEEP,
            },
        )
    return table


def gap_rows(configuration: tuple[str, Row]) -> list[Row]:
    """Criterion C3 on 16 gap positions, filled with zeros or NaN."""
    method, config = configuration
    spec = PROTOCOL["confirmation"]["gaps"]
    clean = tone(59.3, spec["samples"], 0.7)
    table = []
    support = support_length(method, config)
    whole, _ = stream(build(method, config, NEW), clean)
    for fill in spec["fills"]:
        early, returns, worst, silent = 0, [], 0.0, 0
        for k in range(16):
            start = 6011 + 89 * k
            stop = start + spec["length"]
            voltage = clean.copy()
            voltage[start:stop] = 0.0 if fill == "zero" else np.nan
            hz, valid = stream(build(method, config, NEW), voltage)
            early += int(np.sum(valid[stop : stop + support - 1]))
            after = np.flatnonzero(valid[stop:])
            silent += after.size == 0
            if after.size:
                returns.append(int(after[0]))
                difference = np.abs(hz - whole)[stop:][after]
                worst = max(worst, float(difference.max()))
        exact = fill != "zero" or worst <= GAP_TOLERANCE_HZ
        table.append(
            {
                "method": method,
                "options": describe(config),
                "fill": fill,
                "support": support,
                "valid_before_refill": early,
                "min_return": min(returns, default=None),
                "max_return": max(returns, default=None),
                "gaps_without_return": silent,
                "max_difference_hz": f"{worst:.3g}" if returns else None,
                "passed": early == 0 and exact,
            },
        )
    return table


# Secondary tables. Descriptive: no limit applies to them.

Part = tuple[Array, Array]
Case = tuple[str, Row, str, list[Part], int, int]


def compare(case: Case) -> Row:
    """Pool (voltage, reference) records and compare both masks on them.

    ``withdrawn_accurate`` is the share of the scored samples that the rule
    withdraws although their error is at most half a bin.
    """
    method, config, fixture, parts, start, stop = case
    errors, olds, news = [], [], []
    for voltage, reference in parts:
        hz, old, new, _ = masks(method, config, voltage)
        errors.append(np.abs(hz - reference)[start:stop])
        olds.append(old[start:stop])
        news.append(new[start:stop])
    error, old, new = (np.concatenate(x) for x in (errors, olds, news))
    lost = old & ~new
    known = bool(np.isfinite(error).any())

    def summary(mask: Array) -> tuple[float | None, float | None]:
        if not (known and mask.any()):
            return None, None
        return float(np.sqrt(np.mean(error[mask] ** 2))), float(error[mask].max())

    half_bin = half_bin_hz(method, config)
    (rmse_old, max_old), (rmse_new, max_new) = summary(old), summary(new)
    return {
        "method": method,
        "options": describe(config),
        "fixture": fixture,
        "coverage_in_band": float(np.mean(old)),
        "coverage_new": float(np.mean(new)),
        "rmse_in_band_hz": rmse_old,
        "rmse_new_hz": rmse_new,
        "max_error_in_band_hz": max_old,
        "max_error_new_hz": max_new,
        "withdrawn_accurate": (
            float(np.mean(lost & (error <= half_bin))) if known else None
        ),
    }


def constant(voltage: Array, hz: float) -> Part:
    return voltage, np.full(len(voltage), hz)


def tones(hz: float, samples: int = 10_000) -> list[Part]:
    return [constant(tone(hz, samples, p), hz) for p in validity304.PHASES_RAD]


def known_misses() -> list[Case]:
    """Return the inputs of #304 without an in-band tone, and its short windows."""
    cases: list[Case] = []
    n = validity304.SAMPLES
    for method, config in CONFIGURATIONS:
        for kind in validity304.ABSENT:
            part = constant(validity304.absent(kind), np.nan)
            cases.append((method, config, kind, [part], validity304.SETTLE, n))
        for hz in validity304.OUTSIDE_HZ:
            part = constant(validity304.tone(hz), hz)
            label = f"outside {hz:g} Hz"
            cases.append((method, config, label, [part], validity304.SETTLE, n))
    size = validity304.NEAR_SAMPLES
    for method, windows in validity304.NEAR_WINDOWS.items():
        for option in ({}, CORRECTIONS[method]):
            for window in windows:
                short = {"window_size": window, **option}
                for hz in validity304.NEAR_HZ:
                    label = f"near {hz:g} Hz"
                    part = tones(hz, size)
                    cases.append((method, short, label, part, window - 1, size))
    return cases


def legitimate() -> list[Case]:
    """Return in-band tones: band edges, low SNR and short windows."""
    cases: list[Case] = []
    for method, config in CONFIGURATIONS:
        for hz in validity304.EDGES_HZ:
            cases.append((method, config, f"edge {hz:g} Hz", tones(hz), 2_000, 10_000))
        for snr_db in (10.0, 6.0, 3.0, 0.0, -3.0, -6.0):
            parts = []
            for index, hz in enumerate((50.0, 60.0)):
                for phase_index, (voltage, truth) in enumerate(tones(hz)):
                    seed = [512001, int(snr_db) + 100, index, phase_index]
                    drawn = noise(np.random.default_rng(seed), len(voltage), snr_db)
                    parts.append((voltage + drawn, truth))
            label = f"50 and 60 Hz, SNR {snr_db:g} dB"
            cases.append((method, config, label, parts, 2_000, 10_000))
        if "window_policy" in config:
            continue  # this policy ignores window_size
        for window in (128, 256):
            short = {"window_size": window, **config}
            for hz in (50.0, 60.0):
                label = f"window {window}, {hz:g} Hz"
                cases.append((method, short, label, tones(hz), 2_000, 10_000))
    return cases


EVENT = 6_011


def dynamics() -> list[Case]:
    """Return 60 Hz tones with an event, scored in the 200 ms after it.

    Ramps, offsets and harmonics are scored from the event to the end.
    """
    n, index = 12_000, np.arange(12_000)
    after = index >= EVENT
    elapsed = np.where(after, index - EVENT, 0) / FS
    found: list[tuple[str, list[Part], int]] = []

    def add(
        label: str,
        make: Callable[[float], Part],
        stop: int = EVENT + 2_000,
    ) -> None:
        found.append((label, [make(p) for p in validity304.PHASES_RAD], stop))

    def tracked(phase: float, hz: Array) -> Part:
        """Sine whose phase integrates ``hz``."""
        angle = 2 * np.pi * np.concatenate([[0.0], np.cumsum(hz)[:-1]]) / FS
        return np.sin(angle + phase), hz

    for step in (1.0, -5.0, 10.0):
        hz = np.where(after, 60.0 + step, 60.0)
        add(f"frequency step {step:+g} Hz", partial(tracked, hz=hz))
    for rate in (1.0, 10.0, -10.0):
        hz = 60.0 + rate * elapsed
        add(f"ramp {rate:+g} Hz/s", partial(tracked, hz=hz), n)

    def modified(phase: float, jump: float, gain: Array, extra: Array) -> Part:
        angle = 2 * np.pi * 60.0 * index / FS + phase + jump * after
        return constant(gain * np.sin(angle) + extra, 60.0)

    one, zero = np.ones(n), np.zeros(n)
    for degrees in (10, 60, 120, 180):
        jump = float(np.radians(degrees))
        add(
            f"phase jump {degrees} deg",
            partial(modified, jump=jump, gain=one, extra=zero),
        )
    for level in (0.5, 0.1, 0.01, 2.0, 10.0):
        gain = np.where(after, level, 1.0)
        add(
            f"amplitude step to {level:g}",
            partial(modified, jump=0.0, gain=gain, extra=zero),
        )
    decaying = np.where(after, np.exp(-elapsed / 0.05), 0.0)
    for level in (1.0, 3.0):
        extra = level * decaying
        label = f"decaying offset {level:g}, 50 ms"
        add(label, partial(modified, jump=0.0, gain=one, extra=extra))
    for level in (0.1, 0.5, 1.0, 2.0):
        extra = np.full(n, level)
        add(f"offset {level:g}", partial(modified, jump=0.0, gain=one, extra=extra), n)
    for level in (0.1, 0.5, 1.0, 2.0):
        extra = level * np.sin(2 * np.pi * 300.0 * index / FS + 1.0)
        label = f"fifth harmonic {level:g}"
        add(label, partial(modified, jump=0.0, gain=one, extra=extra), n)
    return [
        (method, config, label, parts, EVENT, stop)
        for method, config in CONFIGURATIONS
        for label, parts, stop in found
    ]


GAP_KINDS = {
    "zero, 3000 samples": (3_000, 0.0),
    "noise 0.01 rms, 3000 samples": (3_000, 0.01),
    "zero, 200 samples": (200, 0.0),
}


def dropout(task: tuple[str, Row, str]) -> Row:
    """Repeat the 16 gap positions of #304 in a 60 Hz tone, under both masks."""
    method, config, kind = task
    length, sigma = GAP_KINDS[kind]
    support = support_length(method, config)
    row: Row = {"method": method, "options": describe(config), "gap": kind}
    traces = []
    for k, shift in enumerate(validity304.GAP_SHIFTS):
        start = validity304.GAP[0] + shift
        stop = start + length
        voltage = validity304.tone(60.0)[: stop + 2_000]
        rng = np.random.default_rng([512002, k])
        voltage[start:stop] = sigma * rng.standard_normal(length)
        hz, old, new, _ = masks(method, config, voltage)
        late = min(start + support, stop)
        traces.append((np.abs(hz - 60.0)[stop:], old, new, late, stop))
    for index, name in ((1, "in_band"), (2, "new")):
        worst, back, inside = [], [], []
        for trace in traces:
            error, valid, late, stop = trace[0], trace[index], trace[3], trace[4]
            inside.append(float(np.mean(valid[late:stop])) if late < stop else 0.0)
            after = valid[stop:]
            back.append(int(np.argmax(after)) if after.any() else -1)
            worst.append(float(error[after].max(initial=0.0)))
        row[f"max_valid_late_in_gap_{name}"] = max(inside)
        row[f"min_return_{name}"] = min(back)
        row[f"max_return_{name}"] = max(back)
        row[f"min_worst_error_{name}_hz"] = min(worst)
        row[f"max_worst_error_{name}_hz"] = max(worst)
    hz, valid = stream(build(method, config, OLD), validity304.tone(60.0))
    clean = np.abs(hz - 60.0)[validity304.SETTLE :][valid[validity304.SETTLE :]]
    row["max_error_without_gap_hz"] = float(clean.max())
    return row


def held_support(task: tuple[str, int]) -> Row:
    """Support that measured-support-v1 (#314) counts for RDFT under each mask."""
    from openfreqbench.scenarios.registry import ScenarioRegistry
    from openfreqbench.tuning.selection import trace_support

    scenario, window = task
    config = {"window_size": window}
    voltage = ScenarioRegistry.build(scenario).build().v[:, 0]
    row: Row = {"scenario": scenario, "window_size": window}
    for name, policy in (("in_band", OLD), ("new", NEW)):
        _, valid = stream(build("RDFT", config, policy), voltage)
        support = trace_support(build("RDFT", config, policy), voltage)
        row[f"valid_{name}"] = float(np.mean(valid[1_000:]))
        row[f"supported_{name}"] = support.coverage(1_000)
    return row


HELD = [
    (scenario, window)
    for scenario in (
        "G1_E1_1_Pure_60Hz",
        "G1_E1_Pure_50Hz",
        "G2_E7_Freq_Step_60_to_55",
        "IBR_Nightmare",
    )
    for window in (64, 128, 256, 512, 1024)
]


REVISION_SEED = 312_900
REVISION = {"ar1_noise": 60, "random_walk": 60, "offset 2": 4}


def revision(task: tuple[str, Row, str, bool]) -> Row:
    """Post-hoc trial suggested in review: fresh seeds, with and without the mean.

    It is not registered, selects nothing and confirms nothing.
    """
    method, config, kind, remove_mean = task
    shares = []
    for k in range(REVISION[kind]):
        if kind == "offset 2":
            voltage = tone(NOMINAL_HZ, 10_000, validity304.PHASES_RAD[k]) + 2.0
        else:
            index = list(REVISION).index(kind)
            rng = np.random.default_rng([REVISION_SEED, index, k])
            voltage = no_tone(kind, 10_000, rng)
        new = masks(method, config, voltage, remove_mean=remove_mean).new
        shares.append(float(np.mean(new[2_000:])))
    return {
        "method": method,
        "options": describe(config),
        "class": kind,
        "mean_removed": remove_mean,
        "records": len(shares),
        "coverage_new": float(np.mean(shares)),
        "standard_error": float(np.std(shares, ddof=1) / np.sqrt(len(shares))),
    }


def secondary_tables(jobs: int) -> dict[str, list[Row]]:
    gaps = [(m, c, kind) for m, c in CONFIGURATIONS for kind in GAP_KINDS]
    trials = [
        (method, config, kind, remove_mean)
        for method, config in CONFIGURATIONS
        for kind in REVISION
        for remove_mean in (False, True)
    ]
    with ProcessPoolExecutor(jobs) as pool:
        tables = {
            "fallos304": list(pool.map(compare, known_misses())),
            "tonos": list(pool.map(compare, legitimate())),
            "dinamica": list(pool.map(compare, dynamics())),
            "cortes": list(pool.map(dropout, gaps)),
            "soporte314": list(pool.map(held_support, HELD)),
            "revision": list(pool.map(revision, trials)),
        }
    # After the fact: it describes the failure and does not choose a threshold.
    sweep = measure(PROTOCOL["confirmation"], jobs, True)
    tables["barrido-posterior"] = calibration_table(sweep)
    return tables


def secondary(folder: Path, jobs: int) -> None:
    for name, table in secondary_tables(jobs).items():
        write(folder / f"energia-312-{name}.csv", table)


def check(folder: Path, jobs: int) -> None:
    """Recalculate every table and compare it with the stored one."""
    tables = {
        "calibracion": calibration_table(measure(PROTOCOL["calibration"], jobs, True)),
        "calibracion-v1": calibration_table(measure(FIRST["calibration"], jobs, True)),
        "confirmacion": confirmation_table(jobs),
        "huecos": gap_table(jobs),
        **secondary_tables(jobs),
    }
    found = []
    for name, table in tables.items():
        path = folder / f"energia-312-{name}.csv"
        with path.open(encoding="utf-8", newline="") as stream_:
            stored = list(csv.DictReader(stream_))
        if len(stored) != len(table):
            found.append(f"{name}: {len(stored)} rows stored, {len(table)} calculated")
            continue
        for old, row in zip(stored, table, strict=True):
            if not same(old, formatted(row)):
                found.append(f"{name}: stored {old}, calculated {formatted(row)}")
    if found:
        raise SystemExit("\n".join(found))
    print(f"{len(tables)} tables reproduced")


def same(old: dict[str, str], new: dict[str, str]) -> bool:
    if old.keys() != new.keys():
        return False
    for key, value in old.items():
        if value == new[key]:
            continue  # also covers the label "nan", which float() accepts
        try:
            close = abs(float(value) - float(new[key])) <= validity304.TOLERANCE
        except ValueError:
            return False
        if not close:
            return False
    return True


def gap_table(jobs: int) -> list[Row]:
    with ProcessPoolExecutor(jobs) as pool:
        return [row for rows in pool.map(gap_rows, CONFIGURATIONS) for row in rows]


def write(path: Path, rows: list[Row]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream_:
        writer = csv.DictWriter(stream_, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(formatted(row) for row in rows)


def calibrate(folder: Path, jobs: int) -> None:
    table = calibration_table(measure(PROTOCOL["calibration"], jobs, True))
    write(folder / "energia-312-calibracion.csv", table)
    chosen, text = select(table)
    print("\n".join(text))
    print(f"selected threshold: {chosen}")


def first_attempt(folder: Path, jobs: int) -> None:
    rows = measure(FIRST["calibration"], jobs, True)
    table = calibration_table(rows)
    write(folder / "energia-312-calibracion-v1.csv", table)
    chosen, text = select(table, first=True)
    print("\n".join(text))
    print(f"selected threshold: {chosen}")
    keep = [r for r in rows if r["role"] == "keep"]
    for key, group in grouped(keep, "method", "options"):
        ratio, error = (
            np.concatenate([r[k] for r in group]) for k in ("ratios", "errors")
        )
        low = error[ratio < 0.2]
        if low.size:
            print(
                f"{' '.join(key)}: {low.size} samples below 0.2, "
                f"error {low.min():.2f} to {low.max():.2f} Hz",
            )


def confirm(folder: Path, jobs: int) -> None:
    table, gaps = confirmation_table(jobs), gap_table(jobs)
    write(folder / "energia-312-confirmacion.csv", table)
    write(folder / "energia-312-huecos.csv", gaps)
    parts = {
        "C1_reject": [r for r in table if r["role"] == "reject"],
        "C2_keep": [r for r in table if r["role"] == "keep"],
        "C3_refill": gaps,
    }
    for name, rows in parts.items():
        missed = [r for r in rows if not r["passed"]]
        print(f"{name}: {len(rows) - len(missed)} of {len(rows)} cells pass")
        for row in missed:
            print("  missed", formatted(row))


def main() -> None:
    commands: dict[str, Callable[[Path, int], None]] = {
        "calibrate": calibrate,
        "first": first_attempt,
        "secondary": secondary,
        "check": check,
        "confirm": confirm,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=commands)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    commands[args.command](args.folder, args.jobs)


if __name__ == "__main__":
    main()
