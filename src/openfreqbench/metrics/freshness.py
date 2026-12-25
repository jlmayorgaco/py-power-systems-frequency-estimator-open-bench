"""Freshness contract ``output-freshness-v1`` for the outputs of a method.

A finite frequency can be a new measurement, an old one or a default. The
contract states which, with the time of the data next to the time of delivery.
It is opt-in. ``EstimatorOutput`` and the historical masks do not change, and a
legacy value enters with unknown freshness.

``physical_s`` is the timestamp of the newest observed sample on which a value
depends. It does not describe the centre of the analysis window, and the age
derived from it does not include group delay. A non-finite input sample is not
an observation, so a value computed from one is never ``updated``. A declaration is not evidence:
the validator rejects inconsistent clocks, not a consistent false claim.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import math
from typing import Any, Literal, get_args

import numpy as np
from numpy.typing import ArrayLike, NDArray

SCHEMA = "output-freshness-v1"
# Differences of timestamps carry rounding of about 1e-16 s.
ROUNDING_S = 1e-12

State = Literal["updated", "retained", "substitute", "invalid", "unknown"]
STATES: tuple[State, ...] = get_args(State)
Verdict = Literal["met", "exceeded", "censored", "unavailable"]
Floats = NDArray[np.float64]
Bools = NDArray[np.bool_]


def same_bits(a: float, b: float) -> bool:
    """Compare two finite values bit for bit, so -0.0 differs from 0.0."""
    return float(a).hex() == float(b).hex()


class FreshnessError(ValueError):
    """A stream that violates the contract. ``code`` names the rejection."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class FreshOutput:
    """One delivered value. Times are seconds on the clock of the input."""

    frequency_hz: float
    state: State
    emission_s: float
    physical_s: float | None = None
    reset: bool = False


def legacy_output(
    value: float,
    emission_s: float,
    *,
    valid: bool = True,
    reset: bool = False,
) -> FreshOutput:
    """Accept a value without a declaration, with unknown freshness at most."""
    state: State = "unknown" if valid and math.isfinite(value) else "invalid"
    return FreshOutput(float(value), state, emission_s, None, reset)


class FreshnessValidator:
    """Check one stream in order. A rejected output does not change the state."""

    def __init__(self) -> None:
        self._emission: float | None = None
        self._physical: float | None = None  # newest declared
        self._updated: float | None = None  # newest physical_s of an update
        self._current: FreshOutput | None = None  # last update of the segment

    def accept(self, output: FreshOutput) -> FreshOutput:
        """Return the output, or raise ``FreshnessError`` with its code."""
        self._check_fields(output)
        if self._emission is not None and output.emission_s <= self._emission:
            raise FreshnessError("clock", "emission_s must increase strictly")
        physical = output.physical_s
        if physical is not None:
            if physical > output.emission_s:
                raise FreshnessError("future", "physical_s is later than emission_s")
            if self._physical is not None and physical < self._physical:
                raise FreshnessError("decreasing_physical", "physical_s went back")
        current = None if output.reset else self._current
        if output.state == "updated":
            assert physical is not None
            if self._updated is not None and physical <= self._updated:
                raise FreshnessError("stale_update", "no newer sample supports it")
            current = output
            self._updated = physical
        elif output.state == "retained" and (
            current is None
            or not same_bits(output.frequency_hz, current.frequency_hz)
            or physical != current.physical_s
        ):
            raise FreshnessError(
                "retained_mismatch",
                "it must repeat the last update of the segment",
            )
        self._current = current
        self._emission = output.emission_s
        if physical is not None:
            self._physical = physical
        return output

    @staticmethod
    def _check_fields(output: FreshOutput) -> None:
        if output.state not in STATES:
            raise FreshnessError("fields", f"unknown state {output.state!r}")
        physical = output.physical_s
        if not math.isfinite(output.emission_s) or (
            physical is not None and not math.isfinite(physical)
        ):
            raise FreshnessError("fields", "clocks must be finite")
        if output.state in ("updated", "retained") and physical is None:
            raise FreshnessError("fields", f"{output.state} needs physical_s")
        if output.state in ("invalid", "unknown") and physical is not None:
            raise FreshnessError("fields", f"{output.state} cannot claim physical_s")
        if output.state != "invalid" and not math.isfinite(output.frequency_hz):
            raise FreshnessError("fields", "only an invalid output may be non-finite")


@dataclass(frozen=True, eq=False)
class FreshnessTrace:
    """Validated outputs of one streaming run. NaN marks an absent physical_s.

    The constructor applies ``FreshnessValidator`` and keeps read-only copies.
    """

    frequency_hz: Floats
    state: NDArray[np.str_]
    emission_s: Floats
    physical_s: Floats
    reset: Bools
    schema: str = SCHEMA
    mode: str = "streaming"

    def __post_init__(self) -> None:
        columns = {
            "frequency_hz": np.array(self.frequency_hz, dtype=np.float64),
            "state": np.array(self.state),
            "emission_s": np.array(self.emission_s, dtype=np.float64),
            "physical_s": np.array(self.physical_s, dtype=np.float64),
            "reset": np.array(self.reset, dtype=np.bool_),
        }
        shape = columns["frequency_hz"].shape
        if len(shape) != 1 or not shape[0]:
            raise ValueError("Expected at least one output")
        if any(column.shape != shape for column in columns.values()):
            raise ValueError("Expected columns of equal length")
        validator = FreshnessValidator()
        rows = zip(*(column.tolist() for column in columns.values()), strict=True)
        for hz, state, emission, physical, reset in rows:
            known = None if math.isnan(physical) else physical
            validator.accept(FreshOutput(hz, state, emission, known, reset))
        for name, column in columns.items():
            column.setflags(write=False)
            object.__setattr__(self, name, column)

    @classmethod
    def from_outputs(cls, outputs: Iterable[FreshOutput]) -> FreshnessTrace:
        """Validate a stream from its first output."""
        validator = FreshnessValidator()
        rows = [validator.accept(output) for output in outputs]
        if not rows:
            raise ValueError("Expected at least one output")
        return cls(
            np.array([r.frequency_hz for r in rows], dtype=np.float64),
            np.array([r.state for r in rows]),
            np.array([r.emission_s for r in rows], dtype=np.float64),
            np.array(
                [np.nan if r.physical_s is None else r.physical_s for r in rows],
                dtype=np.float64,
            ),
            np.array([r.reset for r in rows], dtype=np.bool_),
        )


@dataclass(frozen=True, eq=False)
class OfflineResult:
    """Values of a whole-record method. It has no emission clock."""

    frequency_hz: Floats
    state: NDArray[np.str_]
    schema: str = SCHEMA
    mode: str = "offline"


def offline_result(values: ArrayLike, valid: ArrayLike | None = None) -> OfflineResult:
    """Accept the output of ``run()`` with unknown freshness at most."""
    hz = np.array(values, dtype=np.float64)
    mask = np.isfinite(hz)
    if valid is not None:
        declared = np.asarray(valid)
        if declared.dtype.kind != "b" or declared.shape != hz.shape:
            raise ValueError("Expected one boolean per value")
        mask &= declared
    if hz.ndim != 1 or not hz.size:
        raise ValueError("Expected a nonempty one-dimensional vector")
    return OfflineResult(hz, np.where(mask, "unknown", "invalid"))


@dataclass(frozen=True)
class Hold:
    """A run of retained outputs, timed from the update that they repeat."""

    start_s: float
    duration_s: float
    censored: bool


@dataclass(frozen=True)
class AgeSummary:
    """Ages in seconds with their own support. NaN without any declared age."""

    planned: int
    support: int
    median_s: float
    p95_s: float
    max_s: float


@dataclass(frozen=True)
class StateError:
    """Error of the outputs in one state. RMSE is NaN without support."""

    planned: int
    support: int
    rmse_hz: float


def _streaming(trace: FreshnessTrace) -> None:
    if not isinstance(trace, FreshnessTrace):
        raise TypeError("This metric needs a streaming trace with an emission clock")


def _declared(trace: FreshnessTrace) -> bool:
    return not bool(np.isin(trace.state, ("unknown", "invalid")).all())


def acquisitions(trace: FreshnessTrace) -> tuple[float | None, ...]:
    """Return, for each segment, the time to its first update in seconds.

    None means that the segment has no declared update.
    """
    _streaming(trace)
    starts = np.unique(np.r_[0, np.flatnonzero(trace.reset)])
    result: list[float | None] = []
    for start, stop in zip(starts, np.r_[starts[1:], len(trace.state)], strict=True):
        found = np.flatnonzero(trace.state[start:stop] == "updated")
        result.append(
            (
                float(trace.emission_s[start + found[0]] - trace.emission_s[start])
                if found.size
                else None
            ),
        )
    return tuple(result)


def holds(trace: FreshnessTrace) -> tuple[Hold, ...]:
    """Return the observed holds. The end of a segment censors a hold."""
    _streaming(trace)
    result: list[Hold] = []
    origin = math.nan
    retained = trace.state == "retained"
    last = len(retained) - 1
    for i, time in enumerate(trace.emission_s):
        if trace.state[i] == "updated":
            origin = float(time)
        if retained[i] and (i == last or trace.reset[i + 1] or not retained[i + 1]):
            censored = bool(i == last or trace.reset[i + 1])
            result.append(Hold(origin, float(time) - origin, censored))
    return tuple(result)


def ages(trace: FreshnessTrace) -> Floats:
    """Return emission minus physical time, NaN where no data time is declared."""
    _streaming(trace)
    return np.asarray(trace.emission_s - trace.physical_s)


def age_summary(trace: FreshnessTrace) -> AgeSummary:
    """Summarise the ages of every state that declares a data time."""
    age = ages(trace)
    known = age[np.isfinite(age)]
    if not known.size:
        return AgeSummary(age.size, 0, math.nan, math.nan, math.nan)
    return AgeSummary(
        age.size,
        known.size,
        float(np.median(known)),
        float(np.percentile(known, 95)),
        float(np.max(known)),
    )


def age_verdict(
    trace: FreshnessTrace,
    budget_s: float,
    min_support: float,
) -> tuple[Verdict, float]:
    """Return the verdict and the share of all planned instants within budget."""
    age = ages(trace)
    if not np.isfinite(age).any():
        return "unavailable", 0.0
    share = float(np.mean(np.nan_to_num(age, nan=np.inf) <= budget_s + ROUNDING_S))
    return ("met" if share >= min_support else "exceeded"), share


def recovery(
    trace: FreshnessTrace,
    return_s: float,
    until_s: float = math.inf,
) -> float | None:
    """Return the time from the first new sample to an update that uses it."""
    _streaming(trace)
    hit = (
        (trace.state == "updated")
        & (trace.emission_s < until_s)
        & (np.nan_to_num(trace.physical_s, nan=-np.inf) >= return_s)
    )
    index = np.flatnonzero(hit)
    return float(trace.emission_s[index[0]] - return_s) if index.size else None


def tolerance_recovery(
    trace: FreshnessTrace,
    reference_hz: ArrayLike,
    tolerance_hz: float,
    return_s: float,
    until_s: float = math.inf,
) -> float | None:
    """Return the time until the error stays within tolerance up to ``until_s``.

    The error is taken at the emission time. An invalid output is outside.
    """
    _streaming(trace)
    error = np.abs(trace.frequency_hz - _reference(trace, reference_hz))
    inside = (error <= tolerance_hz) & (trace.state != "invalid")
    index = np.flatnonzero(
        (trace.emission_s >= return_s) & (trace.emission_s < until_s),
    )
    if not index.size or not inside[index[-1]]:
        return None
    outside = index[~inside[index]]
    first = outside[-1] + 1 if outside.size else index[0]
    return float(trace.emission_s[first] - return_s)


def _reference(
    result: FreshnessTrace | OfflineResult,
    reference_hz: ArrayLike,
) -> Floats:
    reference = np.asarray(reference_hz, dtype=np.float64)
    if reference.shape != result.frequency_hz.shape:
        raise ValueError("Expected one reference per output")
    return reference


def errors_by_state(
    result: FreshnessTrace | OfflineResult,
    reference_hz: ArrayLike,
) -> dict[State, StateError]:
    """Score each state on its own support, without any time shift.

    Invalid values are counted and never scored.
    """
    error = result.frequency_hz - _reference(result, reference_hz)
    table: dict[State, StateError] = {}
    for state in STATES:
        mask = result.state == state
        scored = error[mask & np.isfinite(error)] if state != "invalid" else error[:0]
        rmse = float(np.sqrt(np.mean(scored**2))) if scored.size else math.nan
        support = int(mask.sum()) if state == "invalid" else scored.size
        table[state] = StateError(error.size, support, rmse)
    return table


def longest_repeated_run(values: ArrayLike) -> int:
    """Return how many further outputs repeat a value bit for bit, at most.

    A heuristic for legacy streams. A method that measures the same number
    twice looks held, and a held value with added noise looks fresh. It must
    not be turned into a state.
    """
    bits = np.asarray(values, dtype=np.float64).copy().view(np.int64)
    longest = run = 0
    for same in bits[1:] == bits[:-1]:
        run = run + 1 if same else 0
        longest = max(longest, run)
    return longest


def verdict(
    trace: FreshnessTrace,
    observed_s: Sequence[float | None],
    budget_s: float,
) -> Verdict:
    """Compare durations with a budget. None is an event that never came."""
    if not _declared(trace):
        return "unavailable"
    if any(value is not None and value > budget_s + ROUNDING_S for value in observed_s):
        return "exceeded"
    return "censored" if any(value is None for value in observed_s) else "met"


def hold_verdict(trace: FreshnessTrace, budget_s: float) -> Verdict:
    """Judge the longest hold. A censored hold can exceed, never meet, a budget.

    A declared stream without any update has nothing to hold and is censored.
    """
    if _declared(trace) and not np.any(trace.state == "updated"):
        return "censored"
    return verdict(
        trace,
        [
            (
                None
                if h.censored and h.duration_s <= budget_s + ROUNDING_S
                else h.duration_s
            )
            for h in holds(trace)
        ],
        budget_s,
    )


def rejection_code(outputs: Iterable[FreshOutput]) -> str | None:
    """Return the code that rejects a stream, or None if it is accepted."""
    try:
        FreshnessTrace.from_outputs(outputs)
    except FreshnessError as error:
        return error.code
    return None


def describe(trace: FreshnessTrace) -> dict[str, Any]:
    """Return the schema, mode and the number of outputs in each state."""
    counts: dict[str, int] = {
        state: int(np.sum(trace.state == state)) for state in STATES
    }
    return {"schema": trace.schema, "mode": trace.mode, **counts}
