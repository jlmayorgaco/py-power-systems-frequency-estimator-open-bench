"""Opt-in rule that keeps candidates without a measurement out of tuning (#314).

``legacy-v1`` ranks candidates by RMSE over the whole record, so a constant
nominal output wins on a nominal tone. ``measured-support-v1`` scores the
supported samples, requires a minimum coverage and checks that the output
responds to the input. The rule and its constants were registered in
``docs/next/protocols/selection314.json``. Changing them needs a new name.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator

LEGACY_POLICY = "legacy-v1"
MEASURED_POLICY = "measured-support-v1"

MINIMUM_COVERAGE = 0.95
PROBE_TIME_SCALE = 0.95
PROBE_TOLERANCE_HZ = 1e-9


class InsufficientSupportError(ValueError):
    """The candidate measured too little of the scored record."""


class UnresponsiveCandidateError(ValueError):
    """The output does not change when every input frequency changes."""


def uses_measured_support(policy: str) -> bool:
    """Return whether ``policy`` is "measured-support-v1"; reject unknown names."""
    if policy not in (LEGACY_POLICY, MEASURED_POLICY):
        raise ValueError(f"Unknown selection_policy: {policy!r}")
    return policy == MEASURED_POLICY


@dataclass(frozen=True)
class SupportedTrace:
    """Frequencies from ``update()`` and the samples backed by a measurement."""

    f_hat: np.ndarray[Any, Any]
    support: np.ndarray[Any, Any]

    def coverage(self, start: int) -> float:
        """Return the supported fraction of the samples from ``start`` on."""
        return float(np.mean(self.support[start:]))


def trace_support(
    estimator: BaseEstimator,
    voltage: np.ndarray[Any, Any],
) -> SupportedTrace:
    """Run ``update()`` over a record, as ``BaseEstimator.run`` does, with support.

    A sample is supported when it is flagged valid and finite, or when it holds
    the value of a supported previous sample bit for bit. Block methods such as
    Goertzel flag only the last sample of each block.
    """
    record = np.asarray(voltage, dtype=float)
    step = 1.0 / float(estimator._config.get("fs", 10_000.0))
    f_hat = np.empty(len(record), dtype=float)
    support = np.zeros(len(record), dtype=bool)
    estimator._n_samples = 0
    estimator.reset()
    held: float | None = None
    for i, sample in enumerate(record):
        estimator._n_samples += 1
        value = sample if record.ndim > 1 else float(sample)
        output = estimator.update(value, timestamp=i * step)
        frequency = float(output.frequency_hz)
        f_hat[i] = frequency
        supported = output.is_valid or frequency == held
        support[i] = supported
        held = frequency if supported else None
    return SupportedTrace(f_hat, support)


def require_coverage(trace: SupportedTrace, start: int) -> float:
    """Return the coverage from ``start`` on, or raise below the minimum."""
    coverage = trace.coverage(start)
    if coverage < MINIMUM_COVERAGE:
        raise InsufficientSupportError(
            f"Measured {coverage:.4f} of the scored samples, "
            f"below {MINIMUM_COVERAGE}. A window longer than the warm-up "
            "needs a larger metrics.warm_up_s",
        )
    return coverage


def slow_down(voltage: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """Return the record read at ``PROBE_TIME_SCALE * t``, of the same shape."""
    record = np.asarray(voltage, dtype=float)
    grid = np.arange(len(record), dtype=float)
    columns = [
        np.interp(grid * PROBE_TIME_SCALE, grid, channel)
        for channel in record.reshape(len(record), -1).T
    ]
    return np.asarray(np.stack(columns, axis=1).reshape(record.shape))


def require_response(
    estimator: BaseEstimator,
    voltage: np.ndarray[Any, Any],
    trace: SupportedTrace,
    start: int,
) -> None:
    """Raise if lowering every input frequency by 5 % leaves the output unchanged."""
    probe = trace_support(estimator, slow_down(voltage))
    supported = trace.support[start:]
    change = np.abs(probe.f_hat[start:] - trace.f_hat[start:])[supported]
    # A nonfinite probe output is a change, and NaN compares false.
    if np.all(change <= PROBE_TOLERANCE_HZ):
        raise UnresponsiveCandidateError(
            f"Output unchanged within {PROBE_TOLERANCE_HZ:g} Hz after lowering "
            f"every input frequency by {1 - PROBE_TIME_SCALE:.0%}",
        )
