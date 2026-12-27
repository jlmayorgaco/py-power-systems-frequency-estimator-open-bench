"""Audit the native freshness declarations of IpDFT, FFTPeak and WLS (#343).

Protocol: docs/next/protocols/freshness343.json. The records, seeds and budgets
are those of freshness278-v1. No audit uses the frequency reference.

``--output`` writes the tables and ``--check`` recalculates and compares them.
``scripts/identity343.py`` compares frequencies and matrix files with a revision.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import copy
import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scripts import freshness278 as base
from scripts.identity343 import label, variants

from openfreqbench.adapters.freshness import (
    Collected,
    Declaration,
    Declared,
    collect_stream,
    first_response,
    native_declaration,
)
from openfreqbench.estimators.common.freshness import FrameFreshness
from openfreqbench.estimators.registry import EstimatorRegistry

FS, N, TIMES = base.FS, base.N, base.TIMES
STEPS = (0.1, 1.0)
TABLES = ("freshness-343-streaming.csv", "freshness-343-checks.csv")
CASES: dict[str, tuple[base.Gaps, str]] = {
    "intact": ((), "hold"),
    "burst_hold": (base.BURSTS, "hold"),
    "burst_nan": (base.BURSTS, "nan"),
    "dead_hold": (base.DEAD, "hold"),
}
Floats = NDArray[np.float64]
Rewrite = Callable[[Declared], Declared]


@dataclass(frozen=True)
class Variant:
    """One registered configuration. ``rewrite`` replaces its declaration."""

    method: str
    options: dict[str, Any] = field(default_factory=dict)
    rewrite: Rewrite | None = None

    @property
    def name(self) -> str:
        return label(self.method, self.options)

    @property
    def legacy(self) -> bool:
        return self.options.get("validity_policy", "legacy-v1") == "legacy-v1"

    def build(self) -> Any:
        return EstimatorRegistry.build(
            self.method,
            config={"fs": float(FS), **self.options},
        )

    def frame(self) -> tuple[int, int, int]:
        """Return the frame length, the hop and the index of the first frame end."""
        config = EstimatorRegistry.get(self.method).default_config() | self.options
        size = int(config["window_size"])
        hop = int(config.get("hop_size", size // 2))
        return size, hop, max(size, hop if self.method == "WLS" else 0) - 1

    def lag(self) -> int:
        return 0 if self.method == "WLS" else 1

    def declare(self, method: Any) -> Declaration:
        native = native_declaration(method)
        change = self.rewrite
        return (lambda output: change(native(output))) if change else native


VARIANTS = tuple(Variant(method, options) for method, options in variants())


def collect(
    variant: Variant,
    voltage: Floats,
    *,
    source: Floats | None = None,
    resets: tuple[int, ...] = (),
) -> tuple[Collected, list[Declared]]:
    """Return the trace and what the method declared at each output."""
    method = variant.build()
    seen: list[Declared] = []

    def declare() -> Declaration:
        inner = variant.declare(method)

        def classify(output: Any) -> Declared:
            seen.append(inner(output))
            return seen[-1]

        return classify

    collected = collect_stream(
        method,
        voltage,
        TIMES[: len(voltage)],
        declare,
        source_s=source,
        resets=resets,
    )
    return collected, seen


def bits(value: float) -> bytes:
    return np.float64(value).tobytes()


def updates(result: Collected) -> list[tuple[int, int]]:
    """Return the output and data indices of every update."""
    trace = result.trace
    found = np.flatnonzero(trace.state == "updated")
    return [(int(i), round(float(trace.physical_s[i]) * FS)) for i in found]


# Audits. Each one returns the first contradiction, or None.


def audit_newest(variant: Variant, voltage: Floats) -> str | None:
    """The value depends on its declared newest sample and on none after it."""
    result, _ = collect(variant, voltage)
    claimed = updates(result)
    if not claimed:
        return "no update to audit"
    wanted = {p for _, p in claimed} | {p + 1 for _, p in claimed}
    method, before = variant.build(), {}
    for k, sample in enumerate(voltage.tolist()):
        if k in wanted:
            before[k] = copy.deepcopy(method)
        method.update(sample, k / FS)

    def changes(i: int, start: int, step: float) -> bool:
        if start > i:
            return False
        clone = copy.deepcopy(before[start])
        for k in range(start, i + 1):
            hz = clone.update(float(voltage[k]) + step, k / FS).frequency_hz
        return bits(hz) != bits(result.trace.frequency_hz[i])

    for i, p in claimed:
        if not any(changes(i, p, step) for step in STEPS):
            return f"output {i} does not depend on sample {p}"
        if any(changes(i, p + 1, step) for step in STEPS):
            return f"output {i} depends on a sample after {p}"
    return None


def audit_support(variant: Variant, voltage: Floats) -> str | None:
    """The samples outside the declared support do not change the value."""
    result, seen = collect(variant, voltage)
    noise = np.random.default_rng(343).standard_normal(len(voltage))
    for i, _ in updates(result):
        last = i - seen[i].lag_samples
        first = max(last + 1 - seen[i].support_samples, 0)
        other = noise[: i + 1].copy()
        other[first : last + 1] = voltage[first : last + 1]
        method = variant.build()
        for k, sample in enumerate(other.tolist()):
            hz = method.update(sample, k / FS).frequency_hz
        if bits(hz) != bits(result.trace.frequency_hz[i]):
            return f"output {i} depends on samples outside {first} to {last}"
    return None


def audit_probe(variant: Variant, voltage: Floats) -> str | None:
    """The #278 probe finds the declared lag at the end of a frame."""
    result, seen = collect(variant, voltage)
    ends = [i for i, _ in updates(result) if i > len(voltage) // 2]
    if not ends:
        return "no update to audit"
    end = ends[0]
    delays = [
        first_response(variant.build, voltage, TIMES[: len(voltage)], end - k)
        for k in (2, 1, 0)
    ]
    found = min((delay for delay in delays if delay is not None), default=None)
    claimed = seen[end].lag_samples
    return None if found == claimed else f"probe {found}, declared {claimed}"


def audit_nan(variant: Variant, voltage: Floats) -> str | None:
    """A frame with a NaN is never an update, and updates return after it."""
    size, hop, first = variant.frame()
    start = first + 1
    stop = start + size + hop
    record = voltage[: stop + 2 * (size + hop)]
    for position in range(start, stop, 37):
        lost = record.copy()
        lost[position] = np.nan
        found = [i for i, _ in updates(collect(variant, lost)[0])]
        inside = [i for i in found if i - size < position <= i]
        if inside:
            return f"NaN at {position} and output {inside[0]} is an update"
        if not any(i > position for i in found):
            return f"NaN at {position} and no later update"
    return None


def audit_reset(variant: Variant, voltage: Floats) -> str | None:
    """A reset leaves nothing of the earlier declaration."""
    size, hop, first = variant.frame()
    for cut in (first + 1 + hop // 3, first + 1 + hop + 5):
        record = voltage[: cut + 3 * (size + hop)]
        whole, seen = collect(variant, record, resets=(cut,))
        method = Variant(variant.method, variant.options, variant.rewrite)
        alone, fresh = collect(method, record[cut:])
        same = (
            whole.trace.frequency_hz[cut:].tobytes()
            == alone.trace.frequency_hz.tobytes()
            and whole.trace.state[cut:].tolist() == alone.trace.state.tolist()
            and seen[cut:] == fresh
        )
        if not same:
            return f"reset at {cut} differs from a new instance"
    return None


AUDITS: dict[str, Callable[[Variant, Floats], str | None]] = {
    "newest": audit_newest,
    "support": audit_support,
    "probe": audit_probe,
    "nan": audit_nan,
    "reset": audit_reset,
}


def without_information() -> dict[str, Floats]:
    t = TIMES[:4000]
    return {
        "silence": np.zeros(4000),
        "constant 0.7": np.full(4000, 0.7),
        "100 Hz tone": np.sin(2 * np.pi * 100 * t + 0.3),
    }


# Mutations of the declaration.


def always_new(declared: Declared) -> Declared:
    return Declared("new")


def zero_lag(declared: Declared) -> Declared:
    if declared.event != "new":
        return declared
    return Declared("new", 0, declared.support_samples + 2)


@contextmanager
def fallback_as_new() -> Iterator[None]:
    """Declare every evaluated frame new, with a support of one sample."""
    original = FrameFreshness.frame

    def frame(self: FrameFreshness, *_: object) -> None:
        self.declared = Declared("new", self._lag, 1)

    FrameFreshness.frame = frame  # type: ignore[method-assign, assignment]
    try:
        yield
    finally:
        FrameFreshness.frame = original  # type: ignore[method-assign]


@contextmanager
def forgotten_reset(method: str) -> Iterator[None]:
    """Keep the declaration of the last output across ``reset()``."""
    cls = EstimatorRegistry.get(method)
    original = cls.reset

    def reset(self: Any) -> None:
        kept = getattr(self, "_freshness", None)
        original(self)
        if kept is not None:
            self._freshness = kept

    cls.reset = reset  # type: ignore[method-assign]
    try:
        yield
    finally:
        cls.reset = original  # type: ignore[method-assign]


def caught(variant: Variant, voltage: Floats) -> list[str]:
    """Return the audits that contradict the declaration of a variant.

    The 100 Hz tone does not count: the unchanged declaration gives updates there.
    """
    found = [name for name, audit in AUDITS.items() if audit(variant, voltage)]
    records = without_information()
    del records["100 Hz tone"]
    return found + [
        name for name, record in records.items() if updates(collect(variant, record)[0])
    ]


class Study:
    """All runs, tables and expectations. Failed expectations stay in a table."""

    def __init__(self) -> None:
        self.streaming: list[base.Row] = []
        self.checks: list[base.Row] = []

    def expect(self, code: str, detail: str, passed: bool, observed: object) -> None:
        self.checks.append(
            {
                "expectation": code,
                "detail": detail,
                "result": "holds" if passed else "failed",
                "observed": str(observed),
            },
        )

    def execute(self) -> None:
        for variant in VARIANTS:
            for nominal in base.NOMINALS:
                self.audits(variant, nominal)
                for seed in base.SEEDS:
                    for case in CASES:
                        self.case(variant, nominal, seed, case)
            self.uninformative(variant)
        for method in ("IpDFT", "FFTPeak", "WLS"):
            self.mutations(method)

    def audits(self, variant: Variant, nominal: float) -> None:
        voltage = base.signal("ramp", nominal, 1)[0]
        for name, audit in AUDITS.items():
            problem = audit(variant, voltage)
            where = f"{variant.name} {nominal} Hz: {name}"
            self.expect("N1", where, problem is None, problem or "no contradiction")

    def case(self, variant: Variant, nominal: float, seed: int, case: str) -> None:
        gaps, repair = CASES[case]
        voltage, reference = base.signal("ramp", nominal, seed)
        source = TIMES
        if gaps:
            voltage, source = base.lose(voltage, gaps, repair)
        result, _ = collect(variant, voltage, source=source)
        trace, valid = result.trace, result.historical_valid
        labels = {
            "case": case,
            "nominal_hz": nominal,
            "seed": seed,
            "method": variant.method,
            "variant": variant.name,
        }
        self.streaming.append(base.measure(labels, result, reference, gaps))
        where = f"{variant.name} {nominal} Hz seed {seed} {case}"
        size, hop, first = variant.frame()
        pairs = updates(result)
        if case == "intact":
            frames = len(range(first, N, hop))
            if variant.legacy:
                passed = len(pairs) == frames
                self.expect("N2", where, passed, f"{len(pairs)} of {frames} frames")
            start = trace.state[:first]
            clock = trace.physical_s[:first]
            passed = bool((start == "substitute").all() and np.isnan(clock).all())
            observed = f"{int(valid[:first].sum())} samples valid in the mask"
            self.expect("N3", where, passed, observed)
            return
        lost = np.zeros(N, dtype=bool)
        for begin, stop in gaps:
            lost[begin:stop] = True
        known = trace.physical_s[np.isfinite(trace.physical_s)]
        inside = int(lost[np.round(known * FS).astype(int)].sum())
        if case != "burst_nan":
            self.expect("N4", f"{where}: data time in a gap", inside == 0, inside)
        if case == "dead_hold":
            late = sum(i >= base.DEAD[0][0] for i, _ in pairs)
            self.expect("N4", f"{where}: updates after the loss", late <= 1, late)
            if variant.legacy and variant.method != "FFTPeak":
                share = float(valid[base.DEAD[0][0] :].mean())
                self.expect("N4", f"{where}: mask", share == 1.0, share)
        if case == "burst_nan":
            wrong = sum(
                bool(lost[max(i + 1 - size, 0) : i + 1].any()) for i, _ in pairs
            )
            self.expect("N5", f"{where}: updates from a NaN", wrong == 0, wrong)
            if variant.legacy and variant.method != "FFTPeak":
                share = float(valid[base.BURSTS[0][0] :].mean())
                self.expect("N5", f"{where}: mask", share == 1.0, share)

    def uninformative(self, variant: Variant) -> None:
        for name, voltage in without_information().items():
            count = len(updates(collect(variant, voltage)[0]))
            where = f"{variant.name}: updates with {name}"
            if name == "100 Hz tone" and variant.method != "WLS":
                self.checks.append(
                    {
                        "expectation": "N6",
                        "detail": where,
                        "result": "reported",
                        "observed": str(count),
                    },
                )
            else:
                self.expect("N6", where, count == 0, count)

    def mutations(self, method: str) -> None:
        voltage = base.signal("ramp", 60, 1)[0]
        for name, found in mutants(method, voltage).items():
            self.expect("N9", f"{method}: {name}", bool(found), ", ".join(found))


def mutants(method: str, voltage: Floats) -> dict[str, list[str]]:
    """Return which audits catch each mutation of the default configuration."""
    result = {"every output new": caught(Variant(method, {}, always_new), voltage)}
    if method != "WLS":
        result["lag 0"] = caught(Variant(method, {}, zero_lag), voltage)
    with fallback_as_new():
        result["fallback as new"] = caught(Variant(method), voltage)
    with forgotten_reset(method):
        result["no declaration reset"] = caught(Variant(method), voltage)
    return result


def tables() -> dict[str, list[base.Row]]:
    study = Study()
    study.execute()
    return dict(zip(TABLES, (study.streaming, study.checks), strict=True))


def differences(folder: Path, built: dict[str, list[base.Row]]) -> list[str]:
    """Compare tables, with the numerical tolerance of the #278 check."""
    found = []
    for name, rows in built.items():
        with (folder / name).open(encoding="utf-8", newline="") as stream:
            stored = list(csv.DictReader(stream))
        if len(stored) != len(rows):
            found.append(f"{name}: {len(stored)} stored rows, {len(rows)} new")
            continue
        for line, (old, row) in enumerate(zip(stored, rows, strict=True), start=2):
            new = base.formatted(row)
            for key in old.keys() | new.keys():
                a, b = old.get(key), new.get(key)
                try:
                    equal = abs(float(a or "") - float(b or "")) <= base.TOLERANCE
                except ValueError:
                    equal = a == b
                if not equal:
                    found.append(f"{name} line {line} {key}: {a} -> {b}")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="existing folder without tables")
    action.add_argument("--check", type=Path, help="folder with the stored tables")
    args = parser.parse_args()
    built = tables()
    if args.check:
        found = differences(args.check, built)
        if found:
            raise SystemExit("\n".join(found))
        print(f"{len(built)} tables reproduced")
        return
    for name, rows in built.items():
        with (args.output / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(base.formatted(row) for row in rows)
    checks = built[TABLES[1]]
    for result in ("holds", "failed", "reported"):
        print(f"{sum(row['result'] == result for row in checks)} rows {result}")
    for row in checks:
        if row["result"] == "failed":
            print(f"{row['expectation']} failed. {row['detail']}: {row['observed']}")


if __name__ == "__main__":
    main()
