"""Run the registered challenges of the output freshness contract (#278).

Protocol: docs/next/protocols/freshness278.json. The reference is used only to
score. It never reaches a method, a declaration or the collector.

The folder ``registrado`` keeps the tables of the registered run, produced by
commit 5f2981f. ``revisado`` has the tables after the review of #319, which
this script reproduces.

``--output`` writes the tables, ``--check`` recalculates and compares them, and
``--identity REV`` compares the 40 registered methods with a Git revision.
"""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Callable
import csv
from dataclasses import replace
from functools import partial
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from openfreqbench.adapters.freshness import (
    Collected,
    Declaration,
    Declared,
    collect_stream,
    first_response,
    goertzel_declaration,
    newest_observed,
    rdft_declaration,
    valid_marks_new,
    zero_crossing_declaration,
)
from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.metrics import freshness as fm

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL: dict[str, Any] = json.loads(
    (ROOT / "docs/next/protocols/freshness278.json").read_text(encoding="utf-8"),
)
BASELINE = "a1dfdfb2925d3db2dfb47a4a6d4329f2c9078bca"
BUDGET = PROTOCOL["budgets"]
FS, N = PROTOCOL["signals"]["fs_hz"], PROTOCOL["signals"]["samples"]
NOMINALS = tuple(PROTOCOL["signals"]["nominal_hz"])
SEEDS = tuple(PROTOCOL["signals"]["seeds"])
TIMES = np.arange(N) / FS
BURSTS = ((4000, 4200), (5000, 5050), (6000, 7000))
DEAD = ((5000, N),)
DELAYS = (1, 20, 200, 800)
PROBES = (4000, 5000, 6000)
CHANGE = 5000
TOLERANCE = 1e-3
TABLES = (
    "freshness-278-streaming.csv",
    "freshness-278-offline.csv",
    "freshness-278-checks.csv",
)

Floats = NDArray[np.float64]
Row = dict[str, Any]
Gaps = tuple[tuple[int, int], ...]
# A method and the factory of its declaration, both for one run.
Setup = tuple[Any, Callable[[], Declaration]]


def signal(kind: str, nominal: float, seed: int) -> tuple[Floats, Floats]:
    """Return the registered voltage and its reference frequency."""
    if kind == "clean_tone":
        return np.sin(2 * np.pi * nominal * TIMES + 0.3), np.full(N, float(nominal))
    rng = np.random.default_rng([278, seed])
    phase = rng.uniform(0, 2 * np.pi)
    noise = 0.01 / math.sqrt(2) * rng.standard_normal(N)
    if kind == "nominal_tone":
        cycles, reference = nominal * TIMES, np.full(N, float(nominal))
    elif kind == "ramp":
        late = np.maximum(TIMES - 0.3, 0)
        cycles = (nominal - 0.7) * TIMES - late**2
        reference = nominal - 0.7 - 2 * late
    else:
        raise ValueError(kind)
    return np.sin(2 * np.pi * cycles + phase) + noise, reference


def lose(voltage: Floats, gaps: Gaps, repair: str) -> tuple[Floats, Floats]:
    """Remove the gaps. Return the delivered voltage and the source clock."""
    observed = np.ones(N, dtype=bool)
    for start, stop in gaps:
        observed[start:stop] = False
    if repair == "nan":
        return np.where(observed, voltage, np.nan), newest_observed(TIMES, observed)
    last = np.maximum.accumulate(np.where(observed, np.arange(N), 0))
    return voltage[last], newest_observed(TIMES, observed)


class Nominal:
    """Control that ignores the voltage. ``wobble`` hides the repetition."""

    def __init__(self, hz: float, wobble: float = 0.0) -> None:
        self.hz, self.wobble = float(hz), wobble
        self.reset()

    def reset(self) -> None:
        self.sign = 1

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        self.sign = -self.sign
        return EstimatorOutput(self.hz + self.sign * self.wobble, True)


class Wrapped:
    """Base of the synthetic controls. Each one states its own event."""

    def __init__(self, base: Setup) -> None:
        self.base, self.inner = base
        self.reset()

    def reset(self) -> None:
        self.base.reset()
        self.classify = self.inner()
        self.event = Declared("withdrawn")
        self.start()

    def start(self) -> None: ...

    def read(self, voltage: float, timestamp: float) -> tuple[float, Declared]:
        output = self.base.update(voltage, timestamp)
        return output.frequency_hz, self.classify(output)

    def declare(self) -> Declaration:
        return lambda output: self.event


class Frozen(Wrapped):
    """Repeat the first measurement for ever."""

    def start(self) -> None:
        self.value: float | None = None

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        if self.value is not None:
            self.event = Declared("same")
            return EstimatorOutput(self.value, True)
        hz, self.event = self.read(voltage, timestamp)
        if self.event.event == "new":
            self.value = hz
        return EstimatorOutput(hz, self.value is not None)


class Delayed(Wrapped):
    """Deliver every output ``samples`` later and declare it."""

    def __init__(self, base: Setup, samples: int) -> None:
        self.samples = samples
        super().__init__(base)

    def start(self) -> None:
        self.queue: deque[tuple[float, Declared]] = deque()

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        self.queue.append(self.read(voltage, timestamp))
        if len(self.queue) <= self.samples:
            self.event = Declared("withdrawn")
            return EstimatorOutput(math.nan, False)
        hz, event = self.queue.popleft()
        self.event = replace(event, lag_samples=event.lag_samples + self.samples)
        return EstimatorOutput(hz, event.event == "new")


class Reported(Wrapped):
    """Report on a grid of 50 samples, and of 400 from ``CHANGE`` on."""

    def start(self) -> None:
        self.index = -1
        self.value: float | None = None

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        self.index += 1
        hz, event = self.read(voltage, timestamp)
        stride = 50 if self.index < CHANGE else 400
        if (self.index - CHANGE) % stride == 0 and event.event == "new":
            self.value, self.event = hz, event
        elif self.value is not None:
            self.event = Declared("same")
        else:
            return EstimatorOutput(math.nan, False)
        return EstimatorOutput(self.value, True)


def build(name: str, nominal: float) -> Any:
    options = dict(PROTOCOL["methods"][name])
    if "nominal_hz" in options:
        options["nominal_hz"] = float(nominal)
    return EstimatorRegistry.build(name, config={"fs": float(FS), **options})


def setup(name: str, nominal: float) -> Setup:
    """Build a registered method with its declaration."""
    method = build(name, nominal)
    if name == "ZeroCrossing":
        return method, lambda: zero_crossing_declaration(method)
    if name == "Goertzel":
        return method, goertzel_declaration
    if name == "RDFT":
        return method, lambda: rdft_declaration(method)
    raise ValueError(f"{name} has no declaration")


def setup_run(
    name: str,
    nominal: float,
    voltage: Floats,
    n: int,
) -> tuple[Any, Floats, Floats, Callable[[], Declaration]]:
    """Return the first arguments of ``collect_stream`` for ``n`` samples."""
    method, declare = setup(name, nominal)
    return method, voltage[:n], TIMES[:n], declare


def own(control: Wrapped) -> Setup:
    return control, control.declare


def ms(value: float | None) -> float | None:
    return None if value is None or math.isnan(value) else 1000 * value


def measure(
    labels: Row,
    collected: Collected,
    reference: Floats,
    gaps: Gaps,
) -> Row:
    """Return every registered metric with its own support."""
    trace = collected.trace
    counts = fm.describe(trace)
    row = {**labels, "planned": N}
    row.update({f"n_{state}": counts[state] for state in fm.STATES})
    row["historical_availability"] = float(np.mean(collected.historical_valid))

    first = fm.acquisitions(trace)[0]
    row["acquisition_ms"] = ms(first)
    row["acquisition_verdict"] = fm.verdict(
        trace,
        [first],
        BUDGET["acquisition_ms"] / 1000,
    )

    found = fm.holds(trace)
    complete = [h.duration_s for h in found if not h.censored]
    row["holds_complete"] = len(complete)
    row["hold_max_ms"] = ms(max(complete, default=None))
    row["holds_censored"] = len(found) - len(complete)
    row["hold_censored_ms"] = ms(
        max((h.duration_s for h in found if h.censored), default=None),
    )
    row["hold_verdict"] = fm.hold_verdict(trace, BUDGET["hold_ms"] / 1000)

    ends = [*(start / FS for start, _ in gaps[1:]), math.inf]
    returns = [(stop / FS, end) for (_, stop), end in zip(gaps, ends) if stop < N]
    state_only = [fm.recovery(trace, *span) for span in returns]
    row["gaps_with_return"] = len(returns)
    row["recovered"] = sum(value is not None for value in state_only)
    row["recovery_max_ms"] = ms(
        max((v for v in state_only if v is not None), default=None),
    )
    row["recovery_verdict"] = (
        fm.verdict(trace, state_only, BUDGET["recovery_ms"] / 1000)
        if returns
        else "not applicable"
    )
    scored = [
        fm.tolerance_recovery(trace, reference, BUDGET["tolerance_hz"], *span)
        for span in returns
    ]
    row["recovered_in_tolerance"] = sum(value is not None for value in scored)
    row["tolerance_recovery_max_ms"] = ms(
        max((v for v in scored if v is not None), default=None),
    )

    age = fm.age_summary(trace)
    row["age_support"] = age.support
    row["age_median_ms"], row["age_p95_ms"] = ms(age.median_s), ms(age.p95_s)
    row["age_max_ms"] = ms(age.max_s)
    for budget in BUDGET["age_ms"]:
        result, share = fm.age_verdict(trace, budget / 1000, BUDGET["min_support"])
        row[f"age_{budget}ms_share"] = share if age.support else None
        row[f"age_{budget}ms_verdict"] = result

    row.update(state_errors(trace, reference))
    row["repeated_run_ms"] = 1000 * fm.longest_repeated_run(trace.frequency_hz) / FS
    return row


def state_errors(
    result: fm.FreshnessTrace | fm.OfflineResult,
    reference: Floats,
) -> Row:
    row = {}
    for state, error in fm.errors_by_state(result, reference).items():
        if state != "invalid":
            row[f"rmse_{state}_hz"] = error.rmse_hz if error.support else None
    return row


class Study:
    """All runs, tables and expectations. Failed expectations stay in a table."""

    def __init__(self, seeds: tuple[int, ...] = SEEDS) -> None:
        self.seeds = seeds
        self.streaming: list[Row] = []
        self.offline: list[Row] = []
        self.checks: list[Row] = []

    def expect(self, code: str, detail: str, passed: bool, observed: object) -> None:
        self.checks.append(
            {
                "expectation": code,
                "detail": detail,
                "result": "holds" if passed else "failed",
                "observed": str(observed),
            },
        )

    def run(
        self,
        case: str,
        label: str,
        route: str,
        chosen: Setup,
        record: tuple[str, float, int],
        *,
        gaps: Gaps = (),
        repair: str = "hold",
        resets: tuple[int, ...] = (),
    ) -> Collected:
        kind, nominal, seed = record
        voltage, reference = signal(kind, nominal, seed)
        source = TIMES
        if gaps:
            voltage, source = lose(voltage, gaps, repair)
        method, declare = chosen
        collected = collect_stream(
            method,
            voltage,
            TIMES,
            None if route == "undeclared" else declare,
            source_s=source,
            resets=resets,
        )
        labels = {
            "case": case,
            "signal": kind,
            "nominal_hz": nominal,
            "seed": seed,
            "method": label,
            "route": route,
        }
        self.streaming.append(measure(labels, collected, reference, gaps))
        return collected

    def execute(self) -> None:
        for nominal in NOMINALS:
            for seed in self.seeds:
                self.natural(nominal, seed)
                self.nominal_controls(nominal, seed)
                self.frozen(nominal, seed)
                self.delays(nominal, seed)
                self.rates(nominal, seed)
                self.missing(nominal, seed)
                self.offline_runs(nominal, seed)
            self.heuristic(nominal)
            self.probes(nominal)

    def natural(self, nominal: float, seed: int) -> None:
        record = ("ramp", nominal, seed)
        where = f"{nominal} Hz seed {seed}"
        cases: list[tuple[str, Gaps]] = [
            ("intact", ()),
            ("burst_hold", BURSTS),
            ("dead_hold", DEAD),
        ]
        for case, gaps in cases:
            for name in ("ZeroCrossing", "Goertzel", "RDFT"):
                result = self.run(
                    case,
                    name,
                    "declared",
                    setup(name, nominal),
                    record,
                    gaps=gaps,
                )
                legacy = self.run(
                    case,
                    name,
                    "undeclared",
                    setup(name, nominal),
                    record,
                    gaps=gaps,
                )
                if not np.array_equal(
                    result.trace.frequency_hz,
                    legacy.trace.frequency_hz,
                ):
                    raise RuntimeError(f"{name}: a declaration changed the output")
                if not gaps:
                    continue
                physical = result.trace.physical_s
                inside = sum(
                    int(np.sum((physical >= a / FS) & (physical < b / FS)))
                    for a, b in gaps
                )
                self.expect(
                    "E6",
                    f"{case} {name} {where}: data times inside a gap",
                    inside == 0,
                    inside,
                )
                if case == "dead_hold":
                    late = int(np.sum(result.trace.state[5000:] == "updated"))
                    self.expect(
                        "E7",
                        f"{name} {where}: updates from sample 5000 on",
                        late <= 1,
                        late,
                    )
                    share = float(np.mean(result.historical_valid[5000:]))
                    if name == "ZeroCrossing":
                        self.expect(
                            "E7",
                            f"{name} {where}: historical availability after the loss",
                            share == 1.0,
                            share,
                        )
            other = (build("IpDFT", nominal), goertzel_declaration)
            self.run(case, "IpDFT", "undeclared", other, record, gaps=gaps)

    def nominal_controls(self, nominal: float, seed: int) -> None:
        for kind in ("ramp", "nominal_tone"):
            record = (kind, nominal, seed)
            where = f"{kind} {nominal} Hz seed {seed}"
            as_default = (
                Nominal(nominal),
                lambda: valid_marks_new(nominal, default_is_sentinel=True),
            )
            as_new = (Nominal(nominal), lambda: valid_marks_new(nominal))
            for route, chosen, state in (
                ("declared", as_default, "substitute"),
                ("undeclared", as_default, "unknown"),
                ("falsely declared", as_new, "updated"),
            ):
                result = self.run("held_nominal", "nominal", route, chosen, record)
                count = int(np.sum(result.trace.state == state))
                share = float(np.mean(result.historical_valid))
                self.expect(
                    "E2" if state == "updated" else "E1",
                    f"{route} {where}: {state} outputs, historical availability",
                    count == N and share == 1.0,
                    (count, share),
                )
                if kind == "nominal_tone" and route == "declared":
                    error = self.streaming[-1]["rmse_substitute_hz"]
                    self.expect("E1", f"{where}: error", error == 0, error)

    def frozen(self, nominal: float, seed: int) -> None:
        chosen = frozen_control(nominal)
        record = ("ramp", nominal, seed)
        trace = self.run("frozen", "ZeroCrossing frozen", "declared", chosen, record)
        self.run(
            "frozen",
            "ZeroCrossing frozen",
            "undeclared",
            frozen_control(nominal),
            record,
        )
        states, found = trace.trace.state, fm.holds(trace.trace)
        updates = np.flatnonzero(states == "updated")
        age = fm.age_summary(trace.trace).max_s
        passed = (
            updates.size == 1
            and bool(np.all(states[updates[0] + 1 :] == "retained"))
            and len(found) == 1
            and found[0].censored
            and math.isclose(age, found[0].duration_s, abs_tol=1e-9)
        )
        self.expect(
            "E3",
            f"{nominal} Hz seed {seed}: updates, holds, maximum age in ms",
            passed,
            (int(updates.size), len(found), round(1000 * age, 3)),
        )

    def delays(self, nominal: float, seed: int) -> None:
        for k in DELAYS:
            chosen = own(Delayed(setup("RDFT", nominal), k))
            result = self.run(
                "known_delay",
                f"RDFT delayed {k}",
                "declared",
                chosen,
                ("ramp", nominal, seed),
            ).trace
            age = fm.ages(result)[result.state == "updated"]
            passed = bool(age.size) and bool(np.all(np.abs(age - k / FS) <= 1e-9))
            self.expect(
                "E4",
                f"{nominal} Hz seed {seed} delay {k}: updates, age range in ms",
                passed,
                (
                    age.size,
                    round(1000 * float(age.min()), 6),
                    round(1000 * float(age.max()), 6),
                ),
            )

    def rates(self, nominal: float, seed: int) -> None:
        chosen = own(Reported(setup("RDFT", nominal)))
        trace = self.run(
            "rate_change",
            "RDFT 50 then 400",
            "declared",
            chosen,
            ("ramp", nominal, seed),
        ).trace
        done = [h for h in fm.holds(trace) if not h.censored]
        for label, wanted, chosen_holds in (
            (
                "before",
                4.9,
                [h for h in done if h.start_s + h.duration_s < CHANGE / FS],
            ),
            ("after", 39.9, [h for h in done if h.start_s >= CHANGE / FS]),
        ):
            seen = sorted({round(1000 * h.duration_s, 6) for h in chosen_holds})
            self.expect(
                "E5",
                f"{nominal} Hz seed {seed} {label}: complete holds, durations in ms",
                seen == [wanted],
                (len(chosen_holds), seen),
            )

    def missing(self, nominal: float, seed: int) -> None:
        record = ("ramp", nominal, seed)
        ends = tuple(stop for _, stop in BURSTS)
        rows = (
            ("RDFT", "RDFT", ()),
            ("RDFT", "RDFT with resets", ends),
            ("ZeroCrossing", "ZeroCrossing", ()),
        )
        for name, label, resets in rows:
            trace = self.run(
                "burst_nan",
                label,
                "declared",
                setup(name, nominal),
                record,
                gaps=BURSTS,
                repair="nan",
                resets=resets,
            ).trace
            if name != "RDFT":
                continue
            late = int(np.sum(trace.state[BURSTS[0][0] :] == "updated"))
            if not resets:
                self.expect(
                    "E8",
                    f"{label} {nominal} Hz seed {seed}: updates after the first loss",
                    late == 0,
                    late,
                )
                continue
            ends_s = [start / FS for start, _ in BURSTS[1:]] + [math.inf]
            back = [fm.recovery(trace, s / FS, e) for s, e in zip(ends, ends_s)]
            self.expect(
                "E8",
                f"{label} {nominal} Hz seed {seed}: recovery in ms",
                all(value is not None for value in back),
                [None if v is None else round(1000 * v, 3) for v in back],
            )

    def offline_runs(self, nominal: float, seed: int) -> None:
        voltage, reference = signal("ramp", nominal, seed)
        for case, v in (
            ("intact", voltage),
            ("burst_hold", lose(voltage, BURSTS, "hold")[0]),
        ):
            for name in ("IpDFT", "Goertzel"):
                result = fm.offline_result(build(name, nominal).run(v))
                self.offline.append(
                    {
                        "case": case,
                        "nominal_hz": nominal,
                        "seed": seed,
                        "method": name,
                        "planned": N,
                        "n_unknown": int(np.sum(result.state == "unknown")),
                        "n_invalid": int(np.sum(result.state == "invalid")),
                        "rmse_unknown_hz": state_errors(result, reference)[
                            "rmse_unknown_hz"
                        ],
                    },
                )

    def heuristic(self, nominal: float) -> None:
        name = "ZeroCrossing"
        trace = self.run(
            "heuristic",
            name,
            "declared",
            setup(name, nominal),
            ("clean_tone", nominal, 0),
        ).trace
        run = fm.longest_repeated_run(trace.frequency_hz)
        updates = np.flatnonzero(trace.state == "updated")
        widest = int(np.diff(updates).max())
        self.expect(
            "E9",
            f"clean {nominal} Hz: updates, repeated run and widest gap in samples",
            run > widest,
            (int(updates.size), run, widest),
        )
        control = Nominal(nominal, 1e-12)
        trace = self.run(
            "heuristic",
            "nominal alternating",
            "undeclared",
            (control, goertzel_declaration),
            ("ramp", nominal, self.seeds[0]),
        ).trace
        run = fm.longest_repeated_run(trace.frequency_hz) + 1
        self.expect("E9", f"alternating {nominal} Hz: run in samples", run == 1, run)

    def probes(self, nominal: float) -> None:
        voltage, _ = signal("ramp", nominal, self.seeds[0])

        delivered, source = lose(voltage, BURSTS, "hold")
        cut = 6100  # inside the last gap
        for name in ("ZeroCrossing", "Goertzel", "RDFT"):
            whole, part = (
                collect_stream(
                    *setup_run(name, nominal, delivered, n),
                    source_s=source[:n],
                ).trace
                for n in (N, cut)
            )
            same = all(
                np.array_equal(
                    getattr(whole, field)[:cut],
                    getattr(part, field),
                    equal_nan=field != "state",
                )
                for field in ("frequency_hz", "state", "emission_s", "physical_s")
            )
            self.expect("E12", f"{name} {nominal} Hz: first {cut} outputs", same, same)

        def smallest(factory: Callable[[], Any]) -> int | None:
            found = [first_response(factory, voltage, TIMES, m) for m in PROBES]
            return min((value for value in found if value is not None), default=None)

        seen = smallest(lambda: Nominal(nominal))
        self.expect("E2", f"nominal {nominal} Hz: probe", seen is None, seen)
        for k in DELAYS:
            seen = smallest(partial(delayed_control, nominal, k))
            self.expect("E4", f"{nominal} Hz delay {k}: probe", seen == k, seen)
            if k == 200:
                # Declares age 0 although the output is 200 samples old.
                false = collect_stream(
                    Delayed(setup("RDFT", nominal), k),
                    voltage,
                    TIMES,
                    lambda: valid_marks_new(60.0),
                ).trace
                claimed = 1000 * float(np.nanmin(fm.ages(false)))
                self.expect(
                    "E4",
                    f"{nominal} Hz delay {k} declared as 0: claimed ms, probe",
                    claimed == 0 and seen is not None and seen > 0,
                    (claimed, seen),
                )


def frozen_control(nominal: float) -> Setup:
    """Build a fresh frozen control."""
    return own(Frozen(setup("ZeroCrossing", nominal)))


def delayed_control(nominal: float, samples: int) -> Delayed:
    return Delayed(setup("RDFT", nominal), samples)


def rejections() -> list[Row]:
    """Pair each defective stream with the same stream without the defect."""
    f = fm.FreshOutput
    start = [f(60.0, "updated", 0.0, 0.0), f(60.1, "updated", 0.1, 0.1)]
    # Code, defective third output, and the same output without the defect.
    cases = [
        ("future", f(60.2, "updated", 0.2, 0.3), f(60.2, "updated", 0.2, 0.2)),
        ("clock", f(60.2, "invalid", 0.05), f(60.2, "invalid", 0.2)),
        ("clock", f(60.2, "invalid", 0.1), f(60.2, "invalid", 0.2)),
        (
            "clock",
            f(60.2, "invalid", 0.0, reset=True),
            f(60.2, "invalid", 0.2, reset=True),
        ),
        (
            "decreasing_physical",
            f(60.2, "substitute", 0.2, 0.0),
            f(60.2, "substitute", 0.2, 0.1),
        ),
        ("stale_update", f(60.2, "updated", 0.2, 0.1), f(60.2, "updated", 0.2, 0.15)),
        (
            "stale_update",
            f(60.2, "updated", 0.2, 0.1, True),
            f(60.2, "updated", 0.2, 0.2, True),
        ),
        (
            "retained_mismatch",
            f(60.0, "retained", 0.2, 0.1),
            f(60.1, "retained", 0.2, 0.1),
        ),
        (
            "retained_mismatch",
            f(60.1, "retained", 0.2, 0.15),
            f(60.1, "retained", 0.2, 0.1),
        ),
        (
            "retained_mismatch",
            f(60.1, "retained", 0.2, 0.1, True),
            f(60.1, "retained", 0.2, 0.1),
        ),
        ("fields", f(60.2, "updated", 0.2), f(60.2, "updated", 0.2, 0.2)),
        ("fields", f(60.2, "unknown", 0.2, 0.2), f(60.2, "unknown", 0.2)),
        ("fields", f(math.nan, "unknown", 0.2), f(math.nan, "invalid", 0.2)),
        ("fields", f(60.2, "invalid", math.inf), f(60.2, "invalid", 0.2)),
        ("fields", f(60.2, cast(Any, "held"), 0.2), f(60.2, "invalid", 0.2)),
    ]
    codes = [
        (
            code,
            fm.rejection_code([*start, bad]),
            fm.rejection_code([*start, good]),
        )
        for code, bad, good in cases
    ]
    return [
        {
            "expectation": "E10",
            "detail": f"{code} {i}: code of the defect, code without it",
            "result": "holds" if (bad, good) == (code, None) else "failed",
            "observed": str((bad, good)),
        }
        for i, (code, bad, good) in enumerate(codes)
    ]


def tables(seeds: tuple[int, ...] = SEEDS) -> dict[str, list[Row]]:
    study = Study(seeds)
    study.execute()
    return dict(
        zip(
            TABLES,
            (study.streaming, study.offline, study.checks + rejections()),
            strict=True,
        ),
    )


def formatted(row: Row) -> dict[str, str]:
    return {
        k: "" if v is None else f"{v:.6f}" if isinstance(v, float) else str(v)
        for k, v in row.items()
    }


def differences(folder: Path) -> list[str]:
    """Recalculate every table and describe the rows that disagree."""
    found = []
    for name, rows in tables().items():
        with (folder / name).open(encoding="utf-8", newline="") as stream:
            stored = list(csv.DictReader(stream))
        new = [formatted(row) for row in rows]
        if len(new) != len(stored):
            found.append(f"{name}: {len(stored)} rows stored, {len(new)} expected")
            continue
        for old_row, new_row in zip(stored, new, strict=True):
            same = old_row.keys() == new_row.keys()
            for key in new_row if same else ():
                try:
                    same &= abs(float(old_row[key]) - float(new_row[key])) <= TOLERANCE
                except ValueError:
                    same &= old_row[key] == new_row[key]
            if not same:
                found.append(f"{name}: stored {old_row}, calculated {new_row}")
    return found


def changes(before: Path, after: Path) -> list[Row]:
    """List every row whose text differs between two folders of tables."""
    found = []
    for name in TABLES:
        rows = []
        for folder in (before, after):
            with (folder / name).open(encoding="utf-8", newline="") as stream:
                rows.append(list(csv.DictReader(stream)))
        for line, (old, new) in enumerate(zip(*rows, strict=True), start=2):
            if old != new:
                found.append(
                    {
                        "table": name,
                        "line": line,
                        "row": " ".join(list(old.values())[:6]),
                        "columns": {
                            k: (old[k], new[k]) for k in old if old[k] != new[k]
                        },
                    },
                )
    return found


def fingerprints() -> dict[str, str]:
    """Hash the plain outputs of the 40 registered methods, without the adapter.

    Runs on any revision, so it uses only the public estimator interface.
    """
    voltage, _ = signal("ramp", 60, 1)
    interrupted, _ = lose(voltage, BURSTS, "hold")
    result = {}
    for name in sorted(EstimatorRegistry.list_names()):
        digest = hashlib.sha256()
        for v in (voltage[:3000], interrupted[3000:6000]):
            method = EstimatorRegistry.build(name, config={"fs": float(FS)})
            for i, sample in enumerate(v.tolist()):
                output = method.update(sample, i / FS)
                digest.update(np.float64(output.frequency_hz).tobytes())
                digest.update(bytes([bool(output.valid)]))
            method = EstimatorRegistry.build(name, config={"fs": float(FS)})
            digest.update(np.asarray(method.run(v), dtype=np.float64).tobytes())
        result[name] = digest.hexdigest()
    return result


def collector_fingerprints() -> int:
    """Compare a plain loop with the collector on every registered method."""
    voltage = signal("ramp", 60, 1)[0][:3000]
    names = sorted(EstimatorRegistry.list_names())
    for name in names:
        plain = EstimatorRegistry.build(name, config={"fs": float(FS)})
        outputs = [plain.update(v, i / FS) for i, v in enumerate(voltage.tolist())]
        hz = np.array([o.frequency_hz for o in outputs], dtype=np.float64)
        valid = np.array([o.valid and math.isfinite(o.frequency_hz) for o in outputs])
        method = EstimatorRegistry.build(name, config={"fs": float(FS)})
        got = collect_stream(method, voltage, TIMES[:3000])
        if (
            got.trace.frequency_hz.tobytes() != hz.tobytes()
            or not np.array_equal(got.historical_valid, valid)
            or not np.isin(got.trace.state, ("unknown", "invalid")).all()
        ):
            raise RuntimeError(f"{name}: the collector changed the output")
    return len(names)


def identity(revision: str) -> int:
    """Run the same fingerprints on the package stored at a Git revision."""
    archive = subprocess.run(
        ["git", "archive", "--format=tar", revision, "src"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(folder, filter="data")
        package = Path(folder) / "src"
        # The new modules do not exist in the old revision. Give them to it as
        # files, so that this script can be imported next to the old estimators.
        for name in (
            "metrics/freshness.py",
            "estimators/common/freshness.py",
            "adapters/freshness.py",
        ):
            target = package / "openfreqbench" / name
            if target.exists():
                raise RuntimeError(f"{revision} already has {name}")
            target.write_bytes((ROOT / "src/openfreqbench" / name).read_bytes())
        output = subprocess.run(
            [sys.executable, __file__, "--fingerprints"],
            env={**os.environ, "PYTHONPATH": str(package)},
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    old = json.loads(output)
    if Path(old.pop("package")).resolve().is_relative_to(ROOT):
        raise RuntimeError("The comparison did not use the stored revision")
    new = fingerprints()
    changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    if changed:
        raise RuntimeError(f"Different from {revision}: {changed}")
    return len(new)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="existing folder without tables")
    action.add_argument("--check", type=Path, help="folder with the stored tables")
    action.add_argument("--identity", metavar="REV")
    action.add_argument("--changes", type=Path, nargs=2, metavar=("OLD", "NEW"))
    action.add_argument("--fingerprints", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.fingerprints:
        import openfreqbench

        print(json.dumps({"package": openfreqbench.__file__, **fingerprints()}))
        return
    if args.changes:
        for row in changes(*args.changes):
            print(f"{row['table']} line {row['line']}: {row['row']}")
            for column, (old, new) in row["columns"].items():
                print(f"  {column}: {old} -> {new}")
        return
    if args.identity:
        print(f"{collector_fingerprints()} methods unchanged by the collector")
        print(f"{identity(args.identity)} methods identical to {args.identity}")
        return
    if args.check:
        found = differences(args.check)
        if found:
            raise SystemExit("\n".join(found))
        print("3 tables reproduced")
        return
    built = tables()
    for name, rows in built.items():
        with (args.output / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(formatted(row) for row in rows)
    checks = built["freshness-278-checks.csv"]
    failed = [row for row in checks if row["result"] == "failed"]
    print(f"{len(checks) - len(failed)} of {len(checks)} check rows hold")
    for row in failed:
        print(f"{row['expectation']} failed. {row['detail']}: {row['observed']}")


if __name__ == "__main__":
    main()
