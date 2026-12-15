"""Compare native RoCoF with a time derivative of physical frequency reference."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class RoCoFSeries:
    source: str
    values_hz_s: NDArray[np.float64]
    valid: NDArray[np.bool_]
    excluded_phase_support: NDArray[np.bool_]

    @property
    def coverage(self) -> int:
        return int(np.count_nonzero(self.valid))


@dataclass(frozen=True)
class RoCoFComparison:
    frequency_source: str
    native: RoCoFSeries | None
    derived: RoCoFSeries
    phase_jump_intervals: NDArray[np.bool_]
    comparison_valid: NDArray[np.bool_]
    native_coverage: int
    derived_coverage: int
    common_coverage: int
    rmse_hz_s: float | None
    mae_hz_s: float | None
    bias_hz_s: float | None


def _vector(values: object, name: str, *, boolean: bool = False) -> NDArray[Any]:
    array = np.asarray(values)
    if array.ndim != 1 or array.size == 0:
        raise ValueError(f"{name} must be a nonempty one-dimensional array")
    if boolean:
        if array.dtype.kind != "b":
            raise ValueError(f"{name} must be boolean")
        return np.asarray(array, dtype=bool)
    return np.asarray(array, dtype=np.float64)


def _align_native(
    target_t: NDArray[np.float64],
    native_t: NDArray[np.float64],
    values: NDArray[np.float64],
    valid: NDArray[np.bool_],
) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    aligned = np.full(target_t.shape, np.nan, dtype=np.float64)
    mask = np.zeros(target_t.shape, dtype=bool)
    right = np.searchsorted(native_t, target_t, side="left")
    for i, j in enumerate(right):
        if j < native_t.size and native_t[j] == target_t[i]:
            if valid[j] and np.isfinite(values[j]):
                aligned[i], mask[i] = values[j], True
        elif 0 < j < native_t.size and valid[j - 1] and valid[j]:
            fraction = (target_t[i] - native_t[j - 1]) / (native_t[j] - native_t[j - 1])
            if np.isfinite(values[j - 1]) and np.isfinite(values[j]):
                aligned[i] = values[j - 1] + fraction * (values[j] - values[j - 1])
                mask[i] = True
    return aligned, mask


def compare_rocof(
    time_s: object,
    frequency_reference_hz: object,
    frequency_valid: object,
    *,
    frequency_source: str,
    native_rocof_hz_s: object | None = None,
    native_valid: object | None = None,
    native_time_s: object | None = None,
    native_source: str = "native estimator RoCoF",
    phase_rad: object | None = None,
    phase_jump_threshold_rad: float = np.pi,
) -> RoCoFComparison:
    """Derive RoCoF and compare on common valid samples in Hz/s.

    Native samples are interpolated onto the reference grid only across adjacent
    valid native samples. A detected phase jump masks the local derivative
    support (the boundary sample and its predecessor); it never creates an
    infinite reference slope. Missing native output remains explicitly absent.
    """
    t = _vector(time_s, "time_s")
    frequency = _vector(frequency_reference_hz, "frequency_reference_hz")
    f_mask = _vector(frequency_valid, "frequency_valid", boolean=True)
    if (
        not frequency_source.strip()
        or t.shape != frequency.shape
        or f_mask.shape != t.shape
    ):
        raise ValueError("Reference source, time, frequency, and mask must be aligned")
    if t.size < 2 or not np.isfinite(t).all() or np.any(np.diff(t) <= 0):
        raise ValueError("Expected at least two finite, strictly increasing timestamps")
    f_mask = f_mask & np.isfinite(frequency)

    phase_jumps = np.zeros(t.size - 1, dtype=bool)
    excluded = np.zeros(t.size, dtype=bool)
    if phase_rad is not None:
        phase = _vector(phase_rad, "phase_rad")
        if phase.shape != t.shape or not np.isfinite(phase).all():
            raise ValueError("Phase must be finite and aligned with reference time")
        if not np.isfinite(phase_jump_threshold_rad) or phase_jump_threshold_rad <= 0:
            raise ValueError("Phase jump threshold must be finite and positive")
        phase_jumps = np.abs(np.diff(phase)) > phase_jump_threshold_rad
        for boundary in np.flatnonzero(phase_jumps):
            excluded[boundary : boundary + 2] = True

    derivative = np.gradient(frequency, t)
    derivative_valid = np.zeros(t.size, dtype=bool)
    derivative_valid[0] = f_mask[0] and f_mask[1]
    derivative_valid[-1] = f_mask[-2] and f_mask[-1]
    if t.size > 2:
        derivative_valid[1:-1] = f_mask[:-2] & f_mask[1:-1] & f_mask[2:]
    derivative_valid &= ~excluded & np.isfinite(derivative)
    derivative = np.asarray(derivative, dtype=np.float64)
    derivative[~derivative_valid] = np.nan
    excluded.setflags(write=False)
    phase_jumps.setflags(write=False)
    derivative.setflags(write=False)
    derivative_valid.setflags(write=False)
    derived = RoCoFSeries(
        f"time derivative of {frequency_source} using nonuniform np.gradient (s)",
        derivative,
        derivative_valid,
        excluded,
    )

    native = None
    native_count = 0
    comparison = np.zeros(t.shape, dtype=bool)
    if native_rocof_hz_s is not None:
        native_values = _vector(native_rocof_hz_s, "native_rocof_hz_s")
        if native_valid is None:
            n_mask = np.isfinite(native_values)
        else:
            n_mask = _vector(native_valid, "native_valid", boolean=True)
            if n_mask.shape != native_values.shape:
                raise ValueError("Native output and validity mask must match")
            n_mask = n_mask & np.isfinite(native_values)
        source_t = (
            t if native_time_s is None else _vector(native_time_s, "native_time_s")
        )
        if (
            source_t.shape != native_values.shape
            or not np.isfinite(source_t).all()
            or np.any(np.diff(source_t) <= 0)
        ):
            raise ValueError(
                "Native timestamps must match output and be strictly increasing",
            )
        aligned, aligned_mask = _align_native(t, source_t, native_values, n_mask)
        native_values = aligned
        n_mask = aligned_mask
        native_values[~n_mask] = np.nan
        native_values.setflags(write=False)
        n_mask.setflags(write=False)
        native = RoCoFSeries(native_source, native_values, n_mask, excluded)
        native_count = native.coverage
        comparison = n_mask & derivative_valid
        comparison.setflags(write=False)

    common_count = int(np.count_nonzero(comparison))
    if native is None or common_count == 0:
        rmse = mae = bias = None
    else:
        error = native.values_hz_s[comparison] - derived.values_hz_s[comparison]
        rmse = float(np.sqrt(np.mean(error**2)))
        mae = float(np.mean(np.abs(error)))
        bias = float(np.mean(error))
    return RoCoFComparison(
        frequency_source,
        native,
        derived,
        phase_jumps,
        comparison,
        native_count,
        derived.coverage,
        common_count,
        rmse,
        mae,
        bias,
    )
