"""Tuning result dataclasses: failed trials and grid-search outcomes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TuningFailure:
    """One grid candidate that could not be scored.

    ``method_id``, ``stage``, ``kind``, ``error_type`` and ``diagnostic`` follow
    ``application.paired.TrialFailure``. ``stage`` is the phase that raised:
    ``configure``, ``run`` or ``metric`` for a candidate, plus ``support`` or
    ``probe`` under ``measured-support-v1``; ``build`` (scenario) or
    ``window`` (record too short to score) for a whole pair. ``diagnostic``
    is the complete exception message. ``seed`` is None when the failure does
    not belong to a seeded waveform.
    """

    method_id: str
    parameters: Mapping[str, Any]
    stage: str
    error_type: str
    diagnostic: str
    seed: int | None = None
    kind: str = "exception"

    @classmethod
    def from_exception(
        cls,
        method_id: str,
        parameters: Mapping[str, Any],
        stage: str,
        error: Exception,
        seed: int | None = None,
    ) -> TuningFailure:
        return cls(
            method_id,
            dict(parameters),
            stage,
            type(error).__name__,
            str(error),
            seed,
        )


class NoValidTrialError(ValueError):
    """Every grid candidate failed, so there is no best configuration."""

    def __init__(self, method_id: str, failures: tuple[TuningFailure, ...]):
        self.method_id = method_id
        self.failures = failures
        message = f"{method_id}: tuning grid is empty"
        if failures:
            first = failures[0]
            message = f"{method_id}: all {len(failures)} tuning trials failed; first at {first.stage}: {first.error_type}: {first.diagnostic}"
        super().__init__(message)

    def __reduce__(self) -> tuple[Any, ...]:
        # The default passes the message to __init__, which needs both fields.
        return (type(self), (self.method_id, self.failures))


class GridSearchOutcome(tuple[dict[str, Any], float]):
    """``(best_params, best_score)`` that also carries the failed trials.

    It unpacks and compares like the plain 2-tuple returned before.
    """

    failures: tuple[TuningFailure, ...]

    def __new__(
        cls,
        best_params: dict[str, Any],
        best_score: float,
        failures: tuple[TuningFailure, ...] = (),
    ) -> GridSearchOutcome:
        outcome = super().__new__(cls, (best_params, best_score))
        outcome.failures = failures
        return outcome

    def __getnewargs__(self) -> tuple[Any, ...]:
        return (self[0], self[1], self.failures)

    @property
    def n_failed_trials(self) -> int:
        return len(self.failures)
