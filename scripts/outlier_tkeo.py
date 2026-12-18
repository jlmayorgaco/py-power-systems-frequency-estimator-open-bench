"""Diagnostics for the pinned P03 and registry TKEO implementations."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import math
from typing import Any

import numpy as np

FS = 10_000.0
TOL = 1e-8


def _difference(a: np.ndarray, b: np.ndarray, mask=None) -> dict[str, Any]:
    if mask is None:
        mask = np.ones(len(a), dtype=bool)
    joint = np.isfinite(a) & np.isfinite(b) & mask
    d = np.abs(a[joint] - b[joint])
    indices = np.flatnonzero(joint)[d > TOL]
    return {
        "joint_finite": int(joint.sum()),
        "finite_mismatches": int(((np.isfinite(a) ^ np.isfinite(b)) & mask).sum()),
        "different": int(indices.size),
        "first_difference": int(indices[0]) if indices.size else None,
        "max_abs_hz": float(d.max()) if d.size else None,
        "rmse_hz": float(np.sqrt(np.mean(d**2))) if d.size else None,
    }


def _blocks(factory: Callable, voltage: np.ndarray, size: int) -> np.ndarray:
    estimator = factory()
    return np.concatenate(
        [
            np.asarray(estimator.step_vectorized(voltage[i : i + size]), dtype=float)
            for i in range(0, len(voltage), size)
        ],
    )


def registry_reference(voltage: np.ndarray, win: int = 167) -> dict[str, Any]:
    """Reconstruct the registry stencil and count hold decisions independently."""
    raw = np.full(len(voltage), 60.0)
    output = raw.copy()
    buf: deque[float] = deque(maxlen=win)
    last = 60.0
    counts = dict(energy_hold=0, range_hold=0, jump_hold=0, window_filled=0)
    for i in range(4, len(voltage)):
        a, b, c, d, e = map(float, voltage[i - 4 : i + 1])
        px = c**2 - b * d
        py = (d - b) ** 2 - (c - a) * (e - c)
        if px <= 1e-4:
            f = last
            counts["energy_hold"] += 1
        else:
            arg = max(-1.0, min(1.0, 1.0 - py / (2.0 * px)))
            f = (0.5 * math.acos(arg) * FS) / (2 * math.pi)
        if not math.isfinite(f) or f > 80 or f < 40:
            f = last
            counts["range_hold"] += 1
        if buf and abs(f - buf[-1]) > 5:
            f = buf[-1]
            counts["jump_hold"] += 1
        buf.append(f)
        last = f
        raw[i] = f
        if len(buf) >= win:
            output[i] = float(np.mean(buf))
            counts["window_filled"] += 1
    return {"output": output, "raw": raw, "counts": counts}


def p03_reference(voltage: np.ndarray) -> dict[str, Any]:
    """Reconstruct a single P03 block, including rejected estimates and EMA."""
    x = np.r_[np.zeros(3), voltage]
    y = np.diff(x, prepend=0.0)
    raw = np.full(len(voltage), 60.0)
    output = raw.copy()
    last = 60.0
    counts = dict(startup_hold=0, energy_hold=0, range_hold=0)
    for i in range(len(voltage)):
        j = i + 3
        if i < 3:
            counts["startup_hold"] += 1
            continue
        px = float(x[j - 1] ** 2 - x[j - 2] * x[j])
        py = float(y[j - 1] ** 2 - y[j - 2] * y[j])
        f = last
        if abs(px) > 1e-10 and py >= 0:
            arg = max(-1.0, min(1.0, 1.0 - py / (2.0 * px)))
            f = math.acos(arg) * FS / (2 * math.pi)
            if not math.isfinite(f) or f > 120 or f < 10:
                f = last
                counts["range_hold"] += 1
        else:
            counts["energy_hold"] += 1
        raw[i] = f
        last = 0.99 * last + 0.01 * f
        output[i] = last
    return {"output": output, "raw": raw, "counts": counts}


def diagnose_tkeo(
    factory: Callable,
    voltage: np.ndarray,
    p03_hz: np.ndarray,
    registry_hz: np.ndarray,
    *,
    traces: dict | None = None,
) -> dict[str, Any]:
    """Compare actual execution paths and independently reconstruct registry output."""
    voltage = np.asarray(voltage, dtype=float)
    p03_hz = np.asarray(p03_hz, dtype=float)
    registry_hz = np.asarray(registry_hz, dtype=float)
    if (
        voltage.ndim != 1
        or not len(voltage)
        or not (voltage.shape == p03_hz.shape == registry_hz.shape)
    ):
        raise ValueError("Expected equally sized nonempty vectors")
    if not np.isfinite(voltage).all():
        raise ValueError("Voltage must be finite")
    estimator = factory()
    scalar = np.array([estimator.step(float(v)) for v in voltage])
    full = _blocks(factory, voltage, len(voltage))
    if traces is not None:
        traces["p03_scalar"] = scalar
    chunks = {}
    for size in (64, 257):
        chunked = _blocks(factory, voltage, size)
        if traces is not None:
            traces[f"p03_block_{size}"] = chunked
        boundary = np.arange(len(voltage)) % size < 3
        chunks[str(size)] = {
            "vs_full": _difference(chunked, full),
            "boundary_samples": int(boundary.sum()),
            "boundary_vs_full": _difference(chunked, full, boundary),
            "other_vs_full": _difference(chunked, full, ~boundary),
        }
    ref = registry_reference(voltage)
    p03_ref = p03_reference(voltage)
    return {
        "scalar_vs_archived_p03": _difference(scalar, p03_hz),
        "full_vector_vs_archived_p03": _difference(full, p03_hz),
        "scalar_vs_full_vector": _difference(scalar, full),
        "scalar_unique_finite": int(np.unique(scalar[np.isfinite(scalar)]).size),
        "block_sizes": chunks,
        "registry_reference_vs_archived": _difference(ref["output"], registry_hz),
        "p03_reference_vs_full": _difference(p03_ref["output"], full),
        "p03_raw_vs_smoothed": _difference(p03_ref["raw"], p03_ref["output"]),
        "p03_decisions": p03_ref["counts"],
        "registry_raw_vs_smoothed": _difference(ref["raw"], ref["output"]),
        "registry_decisions": ref["counts"],
        "interpretation": [
            "P03 tests the block-local index against 3, including scalar calls.",
            "P03 backward differences and registry centered differences require different acos scaling.",
            "Registry uses a 167-sample moving mean after validity and jump checks.",
        ],
    }
