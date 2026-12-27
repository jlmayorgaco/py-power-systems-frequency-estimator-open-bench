"""Optional ``output-freshness-v1`` columns of the matrix (#343).

The recorder watches the outputs of the run that is scored. It never calls the
estimator again and never changes a prediction, a mask or a score.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from openfreqbench.adapters.freshness import (
    Declared,
    collect_stream,
    find_declaration,
)
from openfreqbench.application.identity import array_id
from openfreqbench.estimators.common.types import EstimatorOutput
from openfreqbench.metrics import freshness as fm

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
FRESHNESS_COLUMNS = (
    "freshness_declaration",
    "freshness_rejection",
    *(f"freshness_{state}" for state in fm.STATES),
    "freshness_first_updated_sample",
    "freshness_longest_hold_s",
    "freshness_age_samples",
    "freshness_age_median_s",
    "freshness_age_p95_s",
    "freshness_age_max_s",
    "freshness_state_sha256",
    "freshness_physical_sha256",
)


class FreshnessRecorder:
    """Keep what each output declares, then build the trace with the #278 rules."""

    def __init__(self, estimator: object) -> None:
        self.kind, factory = find_declaration(estimator)
        self._classify = factory() if factory else None
        self._outputs: list[tuple[float, bool]] = []
        self._events: list[Declared] = []

    def see(self, output: EstimatorOutput) -> None:
        """Read the declaration of the output that ``update`` has just returned."""
        self._outputs.append((float(output.frequency_hz), bool(output.valid)))
        if self._classify:
            self._events.append(self._classify(output))

    def summary(self, times_s: Array, voltage: Array) -> Row:
        """Return the columns. A stream that breaks the contract keeps its code."""
        row: Row = dict.fromkeys(FRESHNESS_COLUMNS)
        row["freshness_declaration"] = self.kind
        events = iter(self._events)
        try:
            trace = collect_stream(
                _Replay(self._outputs),
                voltage,
                times_s,
                (lambda: lambda output: next(events)) if self._classify else None,
            ).trace
        except fm.FreshnessError as error:
            row["freshness_rejection"] = error.code
            return row
        for state in fm.STATES:
            row[f"freshness_{state}"] = int(np.sum(trace.state == state))
        updated = np.flatnonzero(trace.state == "updated")
        age = fm.age_summary(trace)
        row.update(
            freshness_first_updated_sample=int(updated[0]) if updated.size else None,
            freshness_longest_hold_s=max(
                (hold.duration_s for hold in fm.holds(trace)),
                default=None,
            ),
            freshness_age_samples=age.support,
            freshness_state_sha256=array_id(
                np.array([fm.STATES.index(state) for state in trace.state.tolist()]),
            ),
            freshness_physical_sha256=array_id(trace.physical_s),
        )
        if age.support:
            row.update(
                freshness_age_median_s=age.median_s,
                freshness_age_p95_s=age.p95_s,
                freshness_age_max_s=age.max_s,
            )
        return row


class _Replay:
    """Deliver recorded outputs again, without the estimator."""

    def __init__(self, outputs: list[tuple[float, bool]]) -> None:
        self._outputs = iter(outputs)

    def reset(self) -> None:
        raise RuntimeError("A recorded stream cannot be reset")

    def update(self, voltage: float, timestamp: float = 0.0) -> EstimatorOutput:
        return EstimatorOutput(*next(self._outputs))
