"""Small, reusable checks for estimator causality declarations."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

CausalityMode = Literal["causal", "semi-causal", "non-causal"]
Cadence = Literal["sample", "block"]
FloatVector = NDArray[np.float64]


@dataclass(frozen=True)
class CausalityDeclaration:
    """Declare output timing, processing cadence, and maximum future input use."""

    mode: CausalityMode
    cadence: Cadence
    future_samples: int = 0

    def __post_init__(self) -> None:
        if self.mode not in ("causal", "semi-causal", "non-causal"):
            raise ValueError("Unsupported causality mode")
        if self.cadence not in ("sample", "block"):
            raise ValueError("Unsupported processing cadence")
        if type(self.future_samples) is not int or self.future_samples < 0:
            raise ValueError("future_samples must be a nonnegative integer")
        if self.mode == "causal" and self.future_samples != 0:
            raise ValueError("Causal declarations must have zero future samples")
        if self.mode != "causal" and self.future_samples == 0:
            raise ValueError("Non-causal declarations must allow future samples")


@dataclass(frozen=True)
class ComparisonResult:
    """Comparison summary; mismatch indices are input indices that differ in any check."""

    passed: bool
    checked_samples: int
    mismatch_indices: tuple[int, ...]
    max_abs_difference: float
    atol: float
    rtol: float


def _samples(values: Sequence[float] | FloatVector) -> FloatVector:
    result = np.asarray(values, dtype=np.float64)
    if result.ndim != 1 or result.size == 0 or not np.isfinite(result).all():
        raise ValueError("Expected a nonempty finite one-dimensional sample vector")
    return result


def _output(
    function: Callable[[FloatVector], Sequence[float] | FloatVector],
    values: FloatVector,
) -> FloatVector:
    result = np.asarray(function(values.copy()), dtype=np.float64)
    if result.shape != values.shape:
        raise ValueError("Expected one output per input sample")
    return result


def _compare(
    left: FloatVector,
    right: FloatVector,
    *,
    atol: float,
    rtol: float,
) -> ComparisonResult:
    close = np.isclose(left, right, atol=atol, rtol=rtol, equal_nan=False)
    indices = tuple(int(index) for index in np.flatnonzero(~close))
    difference = np.abs(left - right)
    if not difference.size:
        max_difference = 0.0
    elif np.isfinite(difference).all():
        max_difference = float(np.max(difference))
    else:
        max_difference = float("inf")
    return ComparisonResult(
        passed=not indices,
        checked_samples=int(left.size),
        mismatch_indices=indices,
        max_abs_difference=max_difference,
        atol=atol,
        rtol=rtol,
    )


def compare_prefixes(
    compute: Callable[[FloatVector], Sequence[float] | FloatVector],
    samples: Sequence[float] | FloatVector,
    prefix_lengths: Sequence[int],
    declaration: CausalityDeclaration,
    *,
    atol: float = 0.0,
    rtol: float = 0.0,
) -> ComparisonResult:
    """Compare each prefix run with the corresponding full-record outputs.

    For a declared future budget K, only output indices with all K future samples
    present in that prefix are compared. The complete record is never truncated
    or padded, so the check measures whether a suffix can change earlier outputs.
    """
    x = _samples(samples)
    if not isinstance(declaration, CausalityDeclaration):
        raise TypeError("Expected a CausalityDeclaration")
    if not np.isfinite(atol) or atol < 0 or not np.isfinite(rtol) or rtol < 0:
        raise ValueError("Tolerances must be finite and nonnegative")
    lengths = tuple(prefix_lengths)
    if not lengths or any(
        type(length) is not int or length <= declaration.future_samples
        for length in lengths
    ):
        raise ValueError("Each prefix must exceed the declared future-sample budget")
    if any(length >= x.size for length in lengths) or len(set(lengths)) != len(lengths):
        raise ValueError(
            "Prefix lengths must be distinct and shorter than the full signal",
        )

    full = _output(compute, x)
    comparisons: list[ComparisonResult] = []
    for length in lengths:
        prefix_output = _output(compute, x[:length])
        available = length - declaration.future_samples
        comparisons.append(
            _compare(full[:available], prefix_output[:available], atol=atol, rtol=rtol),
        )
    mismatches: set[int] = set()
    for result in comparisons:
        mismatches.update(result.mismatch_indices)
    return ComparisonResult(
        passed=all(result.passed for result in comparisons),
        checked_samples=sum(result.checked_samples for result in comparisons),
        mismatch_indices=tuple(sorted(mismatches)),
        max_abs_difference=max(result.max_abs_difference for result in comparisons),
        atol=atol,
        rtol=rtol,
    )


def compare_block_to_samplewise(
    block_compute: Callable[[FloatVector], Sequence[float] | FloatVector],
    update: Callable[[float], float],
    samples: Sequence[float] | FloatVector,
    declaration: CausalityDeclaration,
    *,
    atol: float = 0.0,
    rtol: float = 0.0,
) -> ComparisonResult:
    """Compare a complete block result with sequential updates on identical data."""
    x = _samples(samples)
    if not isinstance(declaration, CausalityDeclaration):
        raise TypeError("Expected a CausalityDeclaration")
    if declaration.cadence != "block":
        raise ValueError("Block comparison requires block cadence")
    if not np.isfinite(atol) or atol < 0 or not np.isfinite(rtol) or rtol < 0:
        raise ValueError("Tolerances must be finite and nonnegative")
    block = _output(block_compute, x)
    streamed = np.asarray([update(float(sample)) for sample in x], dtype=np.float64)
    if streamed.shape != x.shape:
        raise ValueError("Expected one sample-wise output per input sample")
    return _compare(block, streamed, atol=atol, rtol=rtol)
