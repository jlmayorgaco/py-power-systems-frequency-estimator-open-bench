"""Paired window scores on shared physical samples for the research profile."""

from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any

import numpy as np

from openfreqbench.application.research_types import (
    CASES,
    EVENT_S,
    FS_HZ,
    METHODS,
    NOMINAL_HZ,
    SAMPLES,
    Trial,
)
from openfreqbench.metrics.event_windows import Window, WindowSpan, event_windows

EVENT_WINDOWS = tuple(w.key for w in event_windows(NOMINAL_HZ))
STEADY = Window("steady", 0.5, 2.0)
WINDOWS = (*EVENT_WINDOWS, STEADY.key)
MIN_COVERAGE = 0.95
BOOTSTRAP_DRAWS = 10_000
BOOTSTRAP_SEED = 40918


def _windows(scenario: str) -> tuple[Window, ...]:
    if scenario not in CASES:
        raise ValueError("Unknown research scenario")
    return event_windows(NOMINAL_HZ) if scenario == CASES[0] else (STEADY,)


def _validate_trial(trial: Trial) -> None:
    if any(
        isinstance(values, np.ma.MaskedArray)
        or np.asarray(values).dtype.kind not in "iuf"
        for values in (trial.time, trial.voltage, trial.reference, trial.predictions)
    ):
        raise ValueError("Use ordinary real arrays with NaN for missing predictions")
    t = np.asarray(trial.time)
    if t.shape != (SAMPLES,) or not np.isfinite(trial.voltage).all():
        raise ValueError("Expected complete research grid and finite voltages")
    if t.ndim != 1 or not t.size or not np.isfinite(t).all():
        raise ValueError("Expected a nonempty finite time vector")
    if not np.allclose(t, np.arange(t.size) / FS_HZ, rtol=0, atol=1e-12):
        raise ValueError("Expected the zero-origin regular research grid")
    if (
        np.asarray(trial.voltage).shape != t.shape
        or np.asarray(trial.reference).shape != t.shape
    ):
        raise ValueError("Voltage and reference must match the time vector")
    if np.asarray(trial.predictions).shape != (len(METHODS), t.size):
        raise ValueError("Predictions must have shape (3, N)")
    if len(trial.reasons) != len(METHODS):
        raise ValueError("Expected one failure reason per method")
    if not isinstance(trial.signal_sha256, str) or not re.fullmatch(
        r"[a-f0-9]{64}",
        trial.signal_sha256,
    ):
        raise ValueError("Missing signal identity")
    if type(trial.seed) is not int or trial.seed < 0:
        raise ValueError("Expected a nonnegative integer seed")


def score_trial(trial: Trial) -> list[dict[str, Any]]:
    """Score each method on the same finite samples in each half-open window.

    Valid counts are marginal. Common counts and RMSE use the three-way
    intersection with finite reference. A method failure invalidates its
    entire prediction. RMSE is in mHz and is absent for empty intersections.
    """
    return _score(trial, tuple(range(len(METHODS))))


def pair_rows(trial: Trial) -> list[dict[str, Any]]:
    """Score two separate contrasts, each on its own intersection with the reference."""
    return [
        {**r, "baseline": METHODS[i]}
        for i in range(1, len(METHODS))
        for r in _score(trial, (0, i))
    ]


def _score(trial: Trial, indices: tuple[int, ...]) -> list[dict[str, Any]]:
    windows = _windows(trial.scenario)
    _validate_trial(trial)
    reference = np.asarray(trial.reference, dtype=np.float64)
    predictions = np.asarray(trial.predictions, dtype=np.float64)
    rows: list[dict[str, Any]] = []
    for window in windows:
        origin = 0.0 if window.key == STEADY.key else EVENT_S
        span = WindowSpan.resolve(window, FS_HZ, origin)
        start, stop = span.start, span.stop
        expected = stop - start
        ref = reference[start:stop]
        pred = predictions[:, start:stop]
        valid = np.isfinite(pred) & np.isfinite(ref)[None, :]
        for i, reason in enumerate(trial.reasons):
            if reason is not None:
                valid[i] = False
        common_mask = valid[list(indices)].all(axis=0)
        common = int(common_mask.sum())
        for i in indices:
            method = METHODS[i]
            count = int(valid[i].sum())
            reason = trial.reasons[i]
            if reason is None:
                if count < expected:
                    reason = "incomplete_prediction_or_reference"
                elif common / expected < MIN_COVERAGE:
                    reason = _support_reason(len(indices))
            rmse = None
            if common:
                # Scaling avoids overflow in the square for large finite values.
                with np.errstate(over="ignore", invalid="ignore"):
                    error = pred[i, common_mask] - ref[common_mask]
                    scale = float(np.max(np.abs(error)))
                    value = (
                        0.0
                        if scale == 0
                        else float(
                            scale * np.sqrt(np.mean((error / scale) ** 2)) * 1000,
                        )
                    )
                if math.isfinite(value):
                    rmse = value
                else:
                    reason = "nonfinite_rmse"
            rows.append(
                {
                    "scenario": trial.scenario,
                    "seed": trial.seed,
                    "signal_sha256": trial.signal_sha256,
                    "window": window.key,
                    "method": method,
                    "expected": expected,
                    "valid": count,
                    "common": common,
                    "rmse_mhz": rmse,
                    "reason": reason,
                },
            )
    return rows


def _nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _finite_rmse(value: Any) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def _interval(differences: list[float]) -> tuple[float, float]:
    # Resample whole paired realizations, in bounded batches.
    values = np.asarray(differences, dtype=np.float64)
    scale = float(np.max(np.abs(values)))
    if scale == 0:
        return 0.0, 0.0
    values = values / scale
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    means = np.empty(BOOTSTRAP_DRAWS)
    n = len(values)
    batch = max(1, 1_000_000 // n)
    for start in range(0, BOOTSTRAP_DRAWS, batch):
        size = min(batch, BOOTSTRAP_DRAWS - start)
        indices = rng.integers(n, size=(size, n))
        means[start : start + size] = values[indices].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo * scale), float(hi * scale)


def _mean(values: list[float]) -> float:
    # Divide first to avoid overflow in the sum.
    return math.fsum(value / len(values) for value in values)


def summarize(
    rows: list[dict[str, Any]],
    scenarios: list[str],
    seeds: list[int],
) -> list[dict[str, Any]]:
    """Summarize complete planned blocks using paired trial-level differences.

    Missing or invalid trials withhold the entire scenario/window effect.
    Repeated input identities within a scenario invalidate each affected
    realization. Intervals are pointwise and require 60 independent inputs.
    """
    return _summarize(rows, scenarios, seeds, METHODS)


def _support_reason(size: int) -> str:
    return (
        "insufficient_pair_support" if size == 2 else "insufficient_three_way_support"
    )


def summarize_pairs(
    rows: list[dict[str, Any]],
    scenarios: list[str],
    seeds: list[int],
) -> list[dict[str, Any]]:
    """Keep pair-specific scores separate, including when the third method fails."""
    identities: dict[tuple[str, int], str] = {}
    for row in rows:
        if row.get("baseline") not in METHODS[1:]:
            raise ValueError("Unexpected pair identity")
        key = row["scenario"], row["seed"]
        if identities.setdefault(key, row["signal_sha256"]) != row["signal_sha256"]:
            raise ValueError("Different inputs for paired diagnostics")
    return [
        summary
        for baseline in METHODS[1:]
        for summary in _summarize(
            [row for row in rows if row["baseline"] == baseline],
            scenarios,
            seeds,
            (METHODS[0], baseline),
        )
    ]


def _summarize(
    rows: list[dict[str, Any]],
    scenarios: list[str],
    seeds: list[int],
    methods: tuple[str, ...],
) -> list[dict[str, Any]]:
    if not scenarios or len(set(scenarios)) != len(scenarios):
        raise ValueError("Expected distinct scenarios")
    if (
        not seeds
        or any(not _nonnegative_int(s) for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("Expected distinct nonnegative integer seeds")
    window_keys = {
        scenario: tuple(w.key for w in _windows(scenario)) for scenario in scenarios
    }
    groups: dict[tuple[str, int, str], dict[str, dict[str, Any]]] = {}
    identities: dict[str, dict[int, set[str]]] = {s: {} for s in scenarios}
    for row in rows:
        try:
            scenario, seed, window, method = (
                row["scenario"],
                row["seed"],
                row["window"],
                row["method"],
            )
            digest = row["signal_sha256"]
        except KeyError as exc:
            raise ValueError("Missing score identity field") from exc
        if (
            scenario not in window_keys
            or not _nonnegative_int(seed)
            or seed not in seeds
            or window not in window_keys[scenario]
            or method not in methods
            or not isinstance(digest, str)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)
        ):
            raise ValueError("Unexpected score identity")
        group = groups.setdefault((scenario, seed, window), {})
        if method in group:
            raise ValueError("Duplicate score row")
        group[method] = row
        identities[scenario].setdefault(seed, set()).add(digest)

    output: list[dict[str, Any]] = []
    for scenario in scenarios:
        counts = Counter(
            digest for ds in identities[scenario].values() for digest in ds
        )
        inconsistent_seeds = {
            seed for seed, ds in identities[scenario].items() if len(ds) != 1
        }
        duplicate_seeds = {
            seed
            for seed, ds in identities[scenario].items()
            if any(counts[digest] > 1 for digest in ds)
        }
        for window in window_keys[scenario]:
            eligible: list[tuple[float, ...]] = []
            coverage: list[float] = []
            reasons: set[str] = set()
            definition = next(w for w in _windows(scenario) if w.key == window)
            origin = 0.0 if window == STEADY.key else EVENT_S
            span = WindowSpan.resolve(definition, FS_HZ, origin)
            expected_count = span.stop - span.start
            for seed in seeds:
                if seed in inconsistent_seeds:
                    reasons.add("inconsistent_trial")
                if seed in duplicate_seeds:
                    reasons.add("duplicate_input")
                group = groups.get((scenario, seed, window), {})
                if set(group) != set(methods):
                    coverage.append(0.0)
                    reasons.add("missing_trial_or_method")
                    continue
                records = [group[m] for m in methods]
                expected: list[Any] = [r.get("expected") for r in records]
                common: list[Any] = [r.get("common") for r in records]
                valid: list[Any] = [r.get("valid") for r in records]
                coherent = (
                    all(_nonnegative_int(x) for x in (*expected, *common, *valid))
                    and len(set(expected)) == len(set(common)) == 1
                    and expected[0] == expected_count
                    and 0 <= common[0] <= expected[0]
                    and all(common[0] <= v <= expected[0] for v in valid)
                    and common[0] >= sum(valid) - (len(methods) - 1) * expected[0]
                    and len({r["signal_sha256"] for r in records}) == 1
                )
                fraction = common[0] / expected[0] if coherent else 0.0
                coverage.append(fraction)
                problems: set[str] = set()
                if not coherent or seed in inconsistent_seeds:
                    problems.add("inconsistent_trial")
                if seed in duplicate_seeds:
                    problems.add("duplicate_input")
                if coherent and fraction < MIN_COVERAGE:
                    problems.add(_support_reason(len(methods)))
                if any(not _finite_rmse(r.get("rmse_mhz")) for r in records):
                    problems.add("missing_or_invalid_rmse")
                if any(
                    r.get("reason")
                    not in (
                        None,
                        "incomplete_prediction_or_reference",
                        _support_reason(len(methods)),
                    )
                    for r in records
                ):
                    problems.add("trial_failure")
                if problems:
                    reasons.update(problems)
                    continue
                eligible.append(tuple(float(r["rmse_mhz"]) for r in records))
            for i, baseline in enumerate(methods[1:], start=1):
                status = "withheld"
                candidate = control = delta = low = high = None
                if len(eligible) == len(seeds):
                    candidate = _mean([v[0] for v in eligible])
                    control = _mean([v[i] for v in eligible])
                    differences = [v[0] - v[i] for v in eligible]
                    delta = _mean(differences)
                    status = "diagnostic" if len(eligible) < 60 else "ok"
                    if status == "ok":
                        low, high = _interval(differences)
                output.append(
                    {
                        "scenario": scenario,
                        "window": window,
                        "baseline": baseline,
                        "planned": len(seeds),
                        "eligible": len(eligible),
                        "min_coverage": min(coverage),
                        "status": status,
                        "candidate_mhz": candidate,
                        "baseline_mhz": control,
                        "delta_mhz": delta,
                        "low_mhz": low,
                        "high_mhz": high,
                        "reason": (
                            "|".join(sorted(reasons))
                            if reasons
                            else (
                                "fewer_than_60_independent_trials"
                                if status == "diagnostic"
                                else None
                            )
                        ),
                    },
                )
    return output
