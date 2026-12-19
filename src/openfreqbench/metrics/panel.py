"""Shared-support scoring and paired block bootstrap for the fixed panel."""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

FloatArray = NDArray[np.float64]
FS_HZ = 10_000
EVENT = 3_000
WINDOWS = {
    "pre": (2800, 3000),
    "onset": (3001, 3201),
    "early": (3201, 4001),
    "recovery": (4001, 6001),
    "late": (6001, 8001),
    "post": (3001, 8001),
    "startup": (0, 2000),
}


def _real_array(value: ArrayLike, name: str) -> FloatArray:
    if np.ma.isMaskedArray(value) or np.asarray(value).dtype.kind not in "iuf":
        raise ValueError(f"{name} must contain real, unmasked values")
    return np.asarray(value, dtype=np.float64)


def score(y: ArrayLike, f: ArrayLike) -> dict[str, FloatArray]:
    """Score 16 estimates on their common finite reference and estimate support.

    Window names contain RMSE in mHz. Coverage is marginal per method and
    shared coverage is identical for every method. Metrics require at least
    95% shared support in their window. Post metrics use the post window.
    Acquisition is the first finite estimate on the original time grid.
    Recovery is the start of the first 20 ms in-band run, in event-relative
    milliseconds. Missing samples interrupt the run. Unconfirmed recovery is NaN.
    """
    estimates = _real_array(y, "y")
    reference = _real_array(f, "f")
    if reference.shape not in ((8001,), (6001,)) or estimates.shape != (
        16,
        reference.size,
    ):
        raise ValueError(
            "Expected sixteen methods and a matching 8001 or 6001 sample record",
        )
    event = reference.size - 5001
    windows = {
        name: (a + event - EVENT, b + event - EVENT) for name, (a, b) in WINDOWS.items()
    }
    windows["startup"] = (0, min(2000, event))
    valid = np.isfinite(estimates) & np.isfinite(reference)[None, :]
    shared = np.asarray(valid.all(axis=0), dtype=np.bool_)
    result: dict[str, FloatArray] = {}
    for name, (start, stop) in windows.items():
        span = slice(start, stop)
        common = shared[span]
        fraction = float(common.mean())
        result[f"{name}_shared"] = np.full(16, fraction)
        if name in ("pre", "onset", "post", "startup"):
            result[f"{name}_coverage"] = valid[:, span].mean(axis=1)
        key = "startup_mhz" if name == "startup" else name
        result[key] = np.full(16, np.nan)
        if fraction >= 0.95:
            error = estimates[:, span][:, common] - reference[span][common]
            result[key] = np.sqrt(np.mean(error**2, axis=1)) * 1000

    result["peak_mhz"] = np.full(16, np.nan)
    result["bias_mhz"] = np.full(16, np.nan)
    result["exposure_ms"] = np.full(16, np.nan)
    result["recovery_ms"] = np.full(16, np.nan)
    result["acquisition_ms"] = np.full(16, np.nan)
    for method in range(16):
        finite_indices = np.flatnonzero(np.isfinite(estimates[method]))
        if finite_indices.size:
            result["acquisition_ms"][method] = finite_indices[0] * 1000 / FS_HZ

    start, stop = windows["post"]
    common = shared[start:stop]
    if float(common.mean()) >= 0.95:
        error = estimates[:, start:stop][:, common] - reference[start:stop][common]
        result["peak_mhz"] = np.max(np.abs(error), axis=1) * 1000
        result["bias_mhz"] = np.mean(error, axis=1) * 1000
        result["exposure_ms"] = (
            np.count_nonzero(np.abs(error) > 0.5 + 1e-12, axis=1) * 1000 / FS_HZ
        )
        hold = 20 * FS_HZ // 1000
        for method in range(16):
            in_band = np.zeros(stop - start, dtype=bool)
            in_band[common] = np.abs(error[method]) <= 0.1 + 1e-12
            # Consecutive true samples establish a confirmed dwell.
            total = np.r_[0, np.cumsum(in_band)]
            hits = np.flatnonzero(total[hold:] - total[:-hold] == hold)
            if hits.size:
                result["recovery_ms"][method] = (start + hits[0] - event) * 1000 / FS_HZ
    return result


def paired(x: ArrayLike) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
    """Mean, 95% percentile interval, and standard error of paired blocks.

    Rows are the 60 independent blocks. Any nonfinite value withholds the
    entire column. All columns use the same 10,000 bootstrap block draws.
    """
    values = _real_array(x, "x")
    if values.ndim != 2 or values.shape[0] != 60:
        raise ValueError("x must have shape (60, n)")
    n = values.shape[1]
    mean, lo, hi, se = (np.full(n, np.nan) for _ in range(4))
    usable = np.flatnonzero(np.isfinite(values).all(axis=0))
    if not usable.size:
        return mean, lo, hi, se
    rng = np.random.default_rng(2092026)
    indices = rng.integers(60, size=(10_000, 60))
    # Convert paired draws to multiplicities once. Each row still represents
    # exactly 60 blocks, with the same resample shared by every contrast.
    counts = (
        np.bincount(
            (indices + np.arange(10000)[:, None] * 60).ravel(),
            minlength=600000,
        )
        .reshape(10000, 60)
        .astype(float)
    )
    for start in range(0, len(usable), 64):
        col = usable[start : start + 64]
        v = values[:, col]
        mean[col] = np.mean(v, axis=0)
        se[col] = np.std(v, axis=0, ddof=1) / np.sqrt(60)
        draws = counts @ v / 60
        lo[col], hi[col] = np.percentile(draws, [2.5, 97.5], axis=0)
    return mean, lo, hi, se
