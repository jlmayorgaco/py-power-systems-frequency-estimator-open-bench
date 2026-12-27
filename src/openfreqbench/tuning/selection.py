"""Opt-in rules that keep candidates without a measurement out of tuning.

``legacy-v1`` ranks candidates by RMSE over the whole record, so a constant
nominal output wins on a nominal tone. ``measured-support-v1`` scores the
supported samples, requires a minimum coverage and checks that the output
responds to the input (#314). ``measured-support-v2`` also limits how long a
held value counts as support, and uses one warm-up that covers the longest
window in the grid (#345). The rules and their constants were registered in
``docs/next/protocols/selection314.json`` and ``selection345.json``. Changing
them needs a new name.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import logging
from typing import Any

import numpy as np

from openfreqbench.estimators.common.base import BaseEstimator

log = logging.getLogger("ofb.tuning.selection")

LEGACY_POLICY = "legacy-v1"
MEASURED_POLICY = "measured-support-v1"
BOUNDED_POLICY = "measured-support-v2"

MINIMUM_COVERAGE = 0.95
PROBE_TIME_SCALE = 0.95
PROBE_TOLERANCE_HZ = 1e-9
MAXIMUM_HOLD_S = 0.25  # measured-support-v2 only
MINIMUM_SCORED_S = 0.1  # measured-support-v2 only


class InsufficientSupportError(ValueError):
    """The candidate measured too little of the scored record."""


class UnresponsiveCandidateError(ValueError):
    """The output does not change when every input frequency changes."""


def uses_measured_support(policy: str) -> bool:
    """Return whether ``policy`` scores supported samples; reject unknown names."""
    if policy not in (LEGACY_POLICY, MEASURED_POLICY, BOUNDED_POLICY):
        raise ValueError(f"Unknown selection_policy: {policy!r}")
    return policy != LEGACY_POLICY


def longest_window(
    estimator: BaseEstimator,
    candidates: Iterable[dict[str, Any]],
    prepare: Callable[[], None],
) -> int:
    """Return the largest latency, in samples, that any candidate declares.

    ``prepare`` runs after each configuration, before the latency is read. A
    candidate that cannot be configured, or whose latency cannot be read, has no
    window. The search repeats both steps and records the failed trial.
    """
    longest = 0
    for candidate in candidates:
        try:
            estimator.set_params(**candidate)
            prepare()
            longest = max(longest, int(estimator.latency_samples))
        except Exception as exc:
            log.debug("no declared window for %s: %s", candidate, exc)
    return longest


@dataclass(frozen=True)
class SupportedTrace:
    """Frequencies from ``update()`` and the samples backed by a measurement."""

    f_hat: np.ndarray[Any, Any]
    support: np.ndarray[Any, Any]
    # Repetitions that lost support only because the hold limit had passed.
    expired: np.ndarray[Any, Any] | None = None

    def coverage(self, start: int) -> float:
        """Return the supported fraction of the samples from ``start`` on."""
        return float(np.mean(self.support[start:]))


def trace_support(
    estimator: BaseEstimator,
    voltage: np.ndarray[Any, Any],
    max_hold: int | None = None,
) -> SupportedTrace:
    """Run ``update()`` over a record, as ``BaseEstimator.run`` does, with support.

    A sample is supported when it is flagged valid and finite, or when it holds
    the value of a supported previous sample bit for bit. Block methods such as
    Goertzel flag only the last sample of each block. With ``max_hold``, a held
    sample must also be at most that many samples after the last valid one, and
    repeating the value does not extend the limit.
    """
    record = np.asarray(voltage, dtype=float)
    step = 1.0 / float(estimator._config.get("fs", 10_000.0))
    f_hat = np.empty(len(record), dtype=float)
    support = np.zeros(len(record), dtype=bool)
    estimator._n_samples = 0
    estimator.reset()
    expired = np.zeros(len(record), dtype=bool)
    held: float | None = None
    last_valid = 0
    for i, sample in enumerate(record):
        estimator._n_samples += 1
        value = sample if record.ndim > 1 else float(sample)
        output = estimator.update(value, timestamp=i * step)
        frequency = float(output.frequency_hz)
        f_hat[i] = frequency
        if output.is_valid:
            last_valid = i
        backed = output.is_valid or frequency == held
        late = max_hold is not None and i - last_valid > max_hold
        support[i] = backed and not late
        expired[i] = backed and late
        held = frequency if backed else None
    return SupportedTrace(f_hat, support, expired)


def require_coverage(
    trace: SupportedTrace,
    start: int,
    max_hold: int | None = None,
) -> float:
    """Return the coverage from ``start`` on, or raise below the minimum.

    With ``max_hold`` the message gives the share of each cause.
    """
    coverage = trace.coverage(start)
    if coverage < MINIMUM_COVERAGE:
        reason = (
            "A window longer than the warm-up needs a larger metrics.warm_up_s"
            if max_hold is None
            else _unsupported_causes(trace, start, max_hold)
        )
        raise InsufficientSupportError(
            f"Measured {coverage:.4f} of the scored samples, "
            f"below {MINIMUM_COVERAGE}. {reason}",
        )
    return coverage


def _unsupported_causes(trace: SupportedTrace, start: int, max_hold: int) -> str:
    """Say why the samples from ``start`` on have no support."""
    late = 0.0 if trace.expired is None else float(np.mean(trace.expired[start:]))
    other = 1.0 - trace.coverage(start) - late
    causes = []
    if other > 1e-12:
        causes.append(f"{other:.4f} not declared valid and finite")
    if late:
        causes.append(f"{late:.4f} repeated a value for over {max_hold} samples")
    return "Without support: " + ", ".join(causes)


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
