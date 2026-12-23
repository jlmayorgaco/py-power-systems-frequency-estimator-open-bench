"""Adapt a trusted offline Python function to a paired block method."""

from __future__ import annotations

from collections.abc import Callable
import math

import numpy as np
from numpy.typing import ArrayLike, NDArray

from openfreqbench.application.paired import BlockMethod

FloatVector = NDArray[np.float64]
BoolVector = NDArray[np.bool_]
Estimate = Callable[[FloatVector, FloatVector], ArrayLike | tuple[ArrayLike, ArrayLike]]


def reject_masked(value: object) -> None:
    """Never discard a NumPy mask while coercing estimator output to an array."""
    if isinstance(value, np.ma.MaskedArray):
        raise ValueError(
            "Use explicit boolean validity or NaN instead of masked arrays",
        )
    if isinstance(value, list | tuple):
        for element in value:
            reject_masked(element)


def python_function(
    name: str,
    estimate: Estimate,
    *,
    mode: str = "offline",
    units: str = "Hz",
) -> BlockMethod:
    """Wrap estimate(t_s, v_pu) for a complete record on a zero-origin grid.

    The function may return a real vector in Hz, or a vector and boolean mask.
    Nonfinite values are always invalid. The function receives private arrays
    and may modify them without changing the source record. Exceptions propagate.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Expected a nonempty method name")
    if not callable(estimate):
        raise TypeError("estimate must be callable")
    if mode != "offline":
        raise ValueError("Python functions support offline mode only")
    if units != "Hz":
        raise ValueError("Frequency output units must be Hz")

    def compute(
        voltage: FloatVector,
        fs_hz: float,
        nominal_hz: float,
    ) -> tuple[FloatVector, BoolVector]:
        if not all(math.isfinite(rate) and rate > 0 for rate in (fs_hz, nominal_hz)):
            raise ValueError(
                "Expected positive finite sampling and nominal frequencies",
            )
        reject_masked(voltage)
        raw_voltage = np.asarray(voltage)
        if (
            raw_voltage.dtype.kind not in "iuf"
            or raw_voltage.ndim != 1
            or not raw_voltage.size
        ):
            raise ValueError("Expected a nonempty real 1D voltage vector")
        v = np.array(raw_voltage, dtype=np.float64, copy=True)
        if not np.isfinite(v).all():
            raise ValueError("Voltage must contain only finite samples")
        n = v.size
        t = np.arange(n, dtype=np.float64) / fs_hz
        result = estimate(t, v)
        reject_masked(result)
        has_mask = False
        mask_input: ArrayLike | None = None
        if (
            isinstance(result, tuple)
            and len(result) == 2
            and (np.ndim(result[0]) > 0 or np.ndim(result[1]) > 0)
        ):
            result, mask_input = result
            has_mask = True

        if isinstance(result, list | tuple) and any(
            isinstance(x, bool | np.bool_)
            or (isinstance(x, np.ndarray) and x.dtype.kind == "b")
            for x in result
        ):
            raise ValueError("Boolean values are not frequencies")
        raw = np.asarray(result)
        if raw.dtype.kind not in "iuf" or raw.ndim != 1 or raw.shape != (n,):
            raise ValueError(
                f"{name}: expected one real frequency in Hz per input sample (shape {(n,)}), got {raw.shape} with dtype {raw.dtype}",
            )
        values = np.array(raw, dtype=np.float64, copy=True)
        valid = np.isfinite(values)
        if has_mask:
            mask = np.asarray(mask_input)
            if mask.dtype.kind != "b" or mask.shape != values.shape:
                raise ValueError(
                    f"{name}: expected one boolean validity flag per input sample",
                )
            valid &= mask
        values[~np.isfinite(values)] = np.nan
        return values, valid

    return BlockMethod(name, "python-function-offline-v1", compute)
