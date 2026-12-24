"""Small scoring and selection helpers for candidate reports."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from numpy.typing import NDArray

FS_HZ = 10_000
MIN_COVERAGE = 0.95


def _arrays(
    reference: object,
    predictions: object,
    failures: tuple[str | None, ...],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    if any(
        np.ma.isMaskedArray(x) or np.asarray(x).dtype.kind not in "iuf"
        for x in (reference, predictions)
    ):
        raise ValueError("reference and predictions must be ordinary real arrays")
    ref = np.asarray(reference, dtype=np.float64)
    pred = np.asarray(predictions, dtype=np.float64)
    if ref.ndim != 1 or pred.ndim != 2 or pred.shape[1] != ref.size:
        raise ValueError("predictions must have shape (methods, samples)")
    if len(failures) != pred.shape[0] or any(
        x is not None and not isinstance(x, str) for x in failures
    ):
        raise ValueError("failures must contain one None or string per method")
    return ref, pred


def _rmse_mhz(pred: NDArray[np.float64], ref: NDArray[np.float64]) -> float | None:
    # Subtract first to preserve close differences, then scale squares safely.
    with np.errstate(over="ignore", invalid="ignore"):
        error = pred - ref
    if not np.isfinite(error).all():
        return None
    scale = float(np.max(np.abs(error)))
    if scale == 0:
        return 0.0
    with np.errstate(over="ignore", invalid="ignore"):
        value = scale * float(np.sqrt(np.mean((error / scale) ** 2))) * 1000
    return value if math.isfinite(value) else None


def window_scores(
    reference: object,
    predictions: object,
    start: int,
    stop: int,
    failures: tuple[str | None, ...] | list[str | None],
) -> list[dict[str, Any]]:
    """Score a half-open sample window on the finite support shared by all methods."""
    failures = tuple(failures)
    ref, pred = _arrays(reference, predictions, failures)
    if (
        type(start) is not int
        or type(stop) is not int
        or start < 0
        or stop < start
        or stop > ref.size
    ):
        raise ValueError("window must be a valid half-open sample interval")
    expected = stop - start
    r, p = ref[start:stop], pred[:, start:stop]
    valid_mask = np.isfinite(p) & np.isfinite(r)[None, :]
    for i, failure in enumerate(failures):
        if failure not in (None, ""):
            valid_mask[i] = False
    common_mask = (
        valid_mask.all(axis=0) if len(failures) else np.zeros(expected, dtype=bool)
    )
    common = int(common_mask.sum())
    rows = []
    for i, failure in enumerate(failures):
        count = int(valid_mask[i].sum())
        reason = failure or None
        rmse = None
        if reason is None:
            if expected == 0 or common / expected < MIN_COVERAGE:
                reason = "insufficient_common_support"
            else:
                rmse = _rmse_mhz(p[i, common_mask], r[common_mask])
                if rmse is None:
                    reason = "nonfinite_rmse"
                elif count < expected:
                    reason = "incomplete_prediction_or_reference"
        rows.append(
            {
                "expected": expected,
                "valid": count,
                "common": common,
                "rmse_mhz": rmse,
                "reason": reason,
            },
        )
    return rows


def timings(
    reference: object,
    predictions: object,
    event: int | None,
    failures: tuple[str | None, ...] | list[str | None],
) -> list[dict[str, float | None]]:
    """Return acquisition from record start and confirmed event recovery in ms."""
    failures = tuple(failures)
    ref, pred = _arrays(reference, predictions, failures)
    if event is not None and (type(event) is not int or event < 0 or event >= ref.size):
        raise ValueError("event must be None or a valid sample index")
    out = []
    hold = FS_HZ * 20 // 1000
    active = np.isfinite(pred).copy()
    for i, failure in enumerate(failures):
        if failure:
            active[i] = False
    shared = np.isfinite(ref) & active.all(axis=0)
    for estimate, failure in zip(pred, failures, strict=True):
        acquisition = recovery = None
        if not failure:
            finite = np.flatnonzero(np.isfinite(estimate))
            if finite.size:
                acquisition = float(finite[0] * 1000 / FS_HZ)
            start = event + 1 if event is not None else 0
            stop = min(ref.size, start + 5000) if event is not None else 0
            post_common = shared[start:stop]
            if (
                event is not None
                and stop - start >= hold
                and post_common.mean() >= MIN_COVERAGE
            ):
                segment = estimate[start:stop] - ref[start:stop]
                good = post_common & (np.abs(segment) <= 0.1 + 1e-12)
                sums = np.r_[0, np.cumsum(good, dtype=np.int64)]
                hits = np.flatnonzero(sums[hold:] - sums[:-hold] == hold)
                if hits.size:
                    recovery = float((start + hits[0] - event) * 1000 / FS_HZ)
        out.append({"acquisition_ms": acquisition, "recovery_ms": recovery})
    return out


def choose(values: list[float | None]) -> dict[str, int | None]:
    eligible = [
        (i, float(v))
        for i, v in enumerate(values)
        if v is not None and math.isfinite(v)
    ]
    result: dict[str, int | None] = {
        "first": 0 if values else None,
        "typical": None,
        "worst": None,
    }
    if eligible:
        ordered = sorted(v for _, v in eligible)
        middle_values = {ordered[(len(ordered) - 1) // 2], ordered[len(ordered) // 2]}
        result["typical"] = min(i for i, value in eligible if value in middle_values)
        result["worst"] = max(eligible, key=lambda item: (item[1], -item[0]))[0]
    return result


def paired_ci(differences: list[float | None]) -> tuple[float | None, float | None]:
    """Use the research-v1 paired resampler only for complete sets of 60 or more."""
    from openfreqbench.metrics.research import _interval

    valid = [x for x in differences if x is not None and math.isfinite(x)]
    if len(valid) != len(differences) or len(valid) < 60:
        return None, None
    return _interval(valid)
