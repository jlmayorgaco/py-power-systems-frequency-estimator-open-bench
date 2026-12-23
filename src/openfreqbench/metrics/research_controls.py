"""Negative controls scored on the primary research-v1 shared support."""

from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any

import numpy as np

from openfreqbench.application.research_types import (
    EVENT_S,
    FS_HZ,
    NOMINAL_HZ,
    Array,
    Trial,
)
from openfreqbench.metrics.event_windows import WindowSpan
from openfreqbench.metrics.research import (
    MIN_COVERAGE,
    STEADY,
    _finite_rmse,
    _interval,
    _mean,
    _nonnegative_int,
    _windows,
    score_trial,
)

BASELINES = ("nominal_hz", "frozen_candidate")
FREEZE_INDEX = 4999


def _rmse(prediction: Array, reference: Array) -> float | None:
    if not reference.size:
        return None
    with np.errstate(over="ignore", invalid="ignore"):
        error = prediction - reference
        scale = float(np.max(np.abs(error)))
        value = (
            0.0
            if scale == 0
            else float(scale * np.sqrt(np.mean((error / scale) ** 2)) * 1000)
        )
    return value if math.isfinite(value) else None


def control_rows(trial: Trial, mode: str) -> list[dict[str, Any]]:
    """Score both controls on the primary three-method/reference intersection.

    The frozen value is taken only from the candidate at sample 4999. An
    offline candidate cannot supply a causal frozen control.
    """
    if mode not in ("streaming", "offline"):
        raise ValueError("Expected streaming or offline mode")
    primary = score_trial(trial)
    predictions = np.asarray(trial.predictions, dtype=np.float64)
    reference = np.asarray(trial.reference, dtype=np.float64)
    rows: list[dict[str, Any]] = []
    for window in _windows(trial.scenario):
        origin = 0.0 if window.key == STEADY.key else EVENT_S
        span = WindowSpan.resolve(window, FS_HZ, origin)
        pred = predictions[:, span.start : span.stop]
        ref = reference[span.start : span.stop]
        mask = np.isfinite(pred).all(axis=0) & np.isfinite(ref)
        if any(reason is not None for reason in trial.reasons):
            mask[:] = False
        common = int(mask.sum())
        expected = span.stop - span.start
        primary_window = [r for r in primary if r["window"] == window.key]
        candidate = next(r["rmse_mhz"] for r in primary if r["window"] == window.key)
        for baseline in BASELINES:
            reason = None
            value = None
            if any(r is not None for r in trial.reasons):
                reason = "trial_failure"
            elif any(r["reason"] == "nonfinite_rmse" for r in primary_window):
                reason = "nonfinite_rmse"
            elif baseline == "frozen_candidate" and mode == "offline":
                reason = "offline_frozen_candidate_unavailable"
            elif baseline == "frozen_candidate" and not np.isfinite(
                predictions[0, FREEZE_INDEX],
            ):
                reason = "missing_frozen_candidate"
            elif common:
                constant = (
                    float(NOMINAL_HZ)
                    if baseline == "nominal_hz"
                    else float(predictions[0, FREEZE_INDEX])
                )
                value = _rmse(np.full(common, constant), ref[mask])
                if candidate is None or value is None:
                    reason = "nonfinite_rmse"
                elif common / expected < MIN_COVERAGE:
                    reason = "insufficient_three_way_support"
            else:
                reason = "insufficient_three_way_support"
            comparable = reason in (None, "insufficient_three_way_support")
            candidate_score = candidate if comparable else None
            rows.append(
                {
                    "scenario": trial.scenario,
                    "seed": trial.seed,
                    "signal_sha256": trial.signal_sha256,
                    "window": window.key,
                    "baseline": baseline,
                    "expected": expected,
                    "common": common,
                    "candidate_mhz": candidate_score,
                    "baseline_mhz": value,
                    "delta_mhz": (
                        candidate_score - value
                        if candidate_score is not None and value is not None
                        else None
                    ),
                    "reason": reason,
                },
            )
    return rows


def summarize_controls(
    rows: list[dict[str, Any]],
    scenarios: list[str],
    seeds: list[int],
) -> list[dict[str, Any]]:
    """Summarize complete paired blocks with the research-v1 interval rules."""
    if not scenarios or len(set(scenarios)) != len(scenarios):
        raise ValueError("Expected distinct scenarios")
    if (
        not seeds
        or any(not _nonnegative_int(s) for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("Expected distinct nonnegative integer seeds")
    windows = {s: _windows(s) for s in scenarios}
    keys = {s: {w.key for w in ws} for s, ws in windows.items()}
    groups: dict[tuple[str, int, str, str], dict[str, Any]] = {}
    identities: dict[str, dict[int, set[str]]] = {s: {} for s in scenarios}
    for item in rows:
        try:
            scenario, seed, window, baseline, digest = (
                item["scenario"],
                item["seed"],
                item["window"],
                item["baseline"],
                item["signal_sha256"],
            )
        except KeyError as exc:
            raise ValueError("Missing score identity field") from exc
        if (
            scenario not in keys
            or not _nonnegative_int(seed)
            or seed not in seeds
            or window not in keys[scenario]
            or baseline not in BASELINES
            or not isinstance(digest, str)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)
        ):
            raise ValueError("Unexpected score identity")
        key = (scenario, seed, window, baseline)
        if key in groups:
            raise ValueError("Duplicate score item")
        groups[key] = item
        identities[scenario].setdefault(seed, set()).add(digest)

    output: list[dict[str, Any]] = []
    for scenario in scenarios:
        counts = Counter(d for ds in identities[scenario].values() for d in ds)
        inconsistent = {s for s, ds in identities[scenario].items() if len(ds) != 1}
        duplicate = {
            s
            for s, ds in identities[scenario].items()
            if any(counts[d] > 1 for d in ds)
        }
        for window in windows[scenario]:
            origin = 0.0 if window.key == STEADY.key else EVENT_S
            span = WindowSpan.resolve(window, FS_HZ, origin)
            expected = span.stop - span.start
            for baseline in BASELINES:
                eligible: list[tuple[float, float]] = []
                coverage: list[float] = []
                reasons: set[str] = set()
                for seed in seeds:
                    row = groups.get((scenario, seed, window.key, baseline))
                    pair = [
                        groups.get((scenario, seed, window.key, b)) for b in BASELINES
                    ]
                    left, right = pair
                    if left is not None and right is not None:
                        if (
                            left.get("common") != right.get("common")
                            or left.get("expected") != right.get("expected")
                            or (
                                left.get("candidate_mhz") is not None
                                and right.get("candidate_mhz") is not None
                                and left["candidate_mhz"] != right["candidate_mhz"]
                            )
                        ):
                            reasons.add("inconsistent_trial")
                            pair_inconsistent = True
                        else:
                            pair_inconsistent = False
                    else:
                        pair_inconsistent = False
                    if seed in inconsistent:
                        reasons.add("inconsistent_trial")
                    if seed in duplicate:
                        reasons.add("duplicate_input")
                    if row is None:
                        coverage.append(0.0)
                        reasons.add("missing_trial_or_method")
                        continue
                    common: Any = row.get("common")
                    coherent = (
                        _nonnegative_int(row.get("expected"))
                        and row["expected"] == expected
                        and _nonnegative_int(common)
                        and common <= expected
                    )
                    fraction = common / expected if coherent else 0.0
                    coverage.append(fraction)
                    problems: set[str] = set()
                    if not coherent or seed in inconsistent or pair_inconsistent:
                        problems.add("inconsistent_trial")
                    if seed in duplicate:
                        problems.add("duplicate_input")
                    if coherent and fraction < MIN_COVERAGE:
                        problems.add("insufficient_three_way_support")
                    reason = row.get("reason")
                    if reason not in (None, "insufficient_three_way_support"):
                        problems.add(
                            reason if isinstance(reason, str) else "trial_failure",
                        )
                    candidate: Any = row.get("candidate_mhz")
                    control: Any = row.get("baseline_mhz")
                    delta: Any = row.get("delta_mhz")
                    if (
                        not _finite_rmse(candidate)
                        or not _finite_rmse(control)
                        or type(delta) not in (int, float)
                        or not math.isfinite(delta)
                        or delta != candidate - control
                    ):
                        problems.add("missing_or_invalid_rmse")
                    if problems:
                        reasons.update(problems)
                    else:
                        eligible.append((float(candidate), float(control)))
                status = "withheld"
                candidate_mean = control_mean = delta_mean = low = high = None
                if len(eligible) == len(seeds):
                    candidate_mean = _mean([v[0] for v in eligible])
                    control_mean = _mean([v[1] for v in eligible])
                    differences = [v[0] - v[1] for v in eligible]
                    delta_mean = _mean(differences)
                    status = "diagnostic" if len(eligible) < 60 else "ok"
                    if status == "ok":
                        low, high = _interval(differences)
                output.append(
                    {
                        "scenario": scenario,
                        "window": window.key,
                        "baseline": baseline,
                        "planned": len(seeds),
                        "eligible": len(eligible),
                        "min_coverage": min(coverage),
                        "status": status,
                        "candidate_mhz": candidate_mean,
                        "baseline_mhz": control_mean,
                        "delta_mhz": delta_mean,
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
