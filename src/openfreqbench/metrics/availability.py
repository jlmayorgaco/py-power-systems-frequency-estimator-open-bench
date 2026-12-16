"""Per-output availability delay and deadline classification."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from openfreqbench.validation.causality import CausalityDeclaration

AvailabilityStatus = Literal["on_time", "late", "unknown"]
FloatVector = NDArray[np.float64]


@dataclass(frozen=True)
class AvailabilityReport:
    """Observed and declared delays plus explicit counts for each deadline status."""

    reference_time_s: FloatVector
    available_time_s: FloatVector
    deadline_s: FloatVector
    observed_delay_s: FloatVector
    declared_support_delay_s: FloatVector
    status: tuple[AvailabilityStatus, ...]
    on_time_count: int
    late_count: int
    unknown_count: int
    support_violation_count: int


def _time_vector(
    values: Sequence[float | None] | FloatVector | None,
    *,
    name: str,
    size: int | None = None,
) -> FloatVector:
    if values is None:
        if size is None:
            raise ValueError(f"{name} cannot be None without an output count")
        result: FloatVector = np.full(size, np.nan, dtype=np.float64)
    else:
        result = np.asarray(
            [np.nan if value is None else float(value) for value in values],
            dtype=np.float64,
        )
    if result.ndim != 1 or result.size == 0:
        raise ValueError(f"{name} must be a nonempty one-dimensional vector")
    if np.isinf(result).any():
        raise ValueError(
            f"{name} may contain finite values or missing entries, not infinity",
        )
    if size is not None and result.shape != (size,):
        raise ValueError(f"{name} must match the output count")
    return result


def _deadline_vector(
    deadlines_s: float | Sequence[float],
    *,
    size: int,
) -> FloatVector:
    raw = np.asarray(deadlines_s, dtype=np.float64)
    result = (
        np.full(size, float(raw), dtype=np.float64) if raw.ndim == 0 else raw.copy()
    )
    if result.shape != (size,) or not np.isfinite(result).all() or np.any(result < 0):
        raise ValueError("deadlines_s must be finite nonnegative seconds per output")
    return result


def evaluate_availability(
    reference_time_s: Sequence[float | None] | FloatVector,
    available_time_s: Sequence[float | None] | FloatVector | None,
    deadlines_s: float | Sequence[float],
    *,
    fs_hz: float,
    declaration: CausalityDeclaration,
    block_size_samples: int | None = None,
) -> AvailabilityReport:
    """Classify observed output delays and report declared support delay.

    Times and deadlines use seconds on the zero-origin regular sample grid. The
    support delay is the conservative minimum implied by future-sample budget
    and cadence; unknown availability is never inferred from that lower bound.
    Block cadence reports availability at the end of the block containing the
    last declared future sample.
    """
    if not isinstance(declaration, CausalityDeclaration):
        raise TypeError("Expected a CausalityDeclaration")
    if not np.isfinite(fs_hz) or fs_hz <= 0:
        raise ValueError("fs_hz must be finite and positive")
    references = _time_vector(reference_time_s, name="reference_time_s")
    available = _time_vector(
        available_time_s,
        name="available_time_s",
        size=references.size,
    )
    deadlines = _deadline_vector(deadlines_s, size=references.size)
    if declaration.cadence == "sample":
        if block_size_samples is not None:
            raise ValueError("block_size_samples is only valid for block cadence")
        block_size = 1
    else:
        if type(block_size_samples) is not int or block_size_samples < 1:
            raise ValueError("Block cadence requires a positive block_size_samples")
        block_size = block_size_samples

    observed_delay = np.full(references.shape, np.nan, dtype=np.float64)
    declared_delay = np.full(references.shape, np.nan, dtype=np.float64)
    status: list[AvailabilityStatus] = []
    support_violations = 0
    sample_period = 1.0 / float(fs_hz)
    for index, (reference, available_at, deadline) in enumerate(
        zip(references, available, deadlines, strict=True),
    ):
        if not np.isfinite(reference):
            status.append("unknown")
            continue
        sample_position = reference * fs_hz
        sample_index = round(sample_position)
        if not np.isclose(sample_position, sample_index, rtol=0.0, atol=1e-8):
            raise ValueError(
                "reference_time_s must lie on the declared regular sample grid",
            )
        needed_index = sample_index + declaration.future_samples
        if declaration.cadence == "block":
            available_index = ((needed_index // block_size) + 1) * block_size - 1
        else:
            available_index = needed_index
        declared_delay[index] = (available_index - sample_index) * sample_period

        if not np.isfinite(available_at):
            status.append("unknown")
            continue
        delay = float(available_at - reference)
        if delay < -1e-12:
            raise ValueError("available_time_s cannot precede reference_time_s")
        delay = max(0.0, delay)
        observed_delay[index] = delay
        if delay + 1e-12 < declared_delay[index]:
            support_violations += 1
        status.append("on_time" if delay <= deadline + 1e-12 else "late")

    status_tuple = tuple(status)
    references.setflags(write=False)
    available.setflags(write=False)
    deadlines.setflags(write=False)
    observed_delay.setflags(write=False)
    declared_delay.setflags(write=False)
    return AvailabilityReport(
        references,
        available,
        deadlines,
        observed_delay,
        declared_delay,
        status_tuple,
        status_tuple.count("on_time"),
        status_tuple.count("late"),
        status_tuple.count("unknown"),
        support_violations,
    )
