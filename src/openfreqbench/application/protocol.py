"""Immutable evaluation rules for scoring fixed frequency predictions."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

import numpy as np
from numpy.typing import NDArray

from openfreqbench.metrics.event_windows import (
    Window,
    WindowScore,
    WindowSpan,
    event_windows,
    score_span,
)

if TYPE_CHECKING:
    from openfreqbench.application.paired import EventCase, PairedTrial


@dataclass(frozen=True)
class EvaluationProtocol:
    """Versioned rules on a zero-origin regular grid, with complete coverage required."""

    protocol_id: str
    version: int
    windows: tuple[Window, ...]
    mode: Literal["event", "absolute"] = "event"
    grid: str = "regular-zero-v1"
    coverage: str = "complete"

    def __post_init__(self) -> None:
        if not isinstance(self.protocol_id, str) or not self.protocol_id.strip():
            raise ValueError("Expected a protocol id")
        if type(self.version) is not int or self.version != 1:
            raise ValueError("Unsupported protocol version")
        if self.mode not in ("event", "absolute"):
            raise ValueError("Unsupported protocol mode")
        if self.grid != "regular-zero-v1" or self.coverage != "complete":
            raise ValueError("Unsupported grid or coverage rule")
        windows = tuple(self.windows)
        if not windows or any(not isinstance(w, Window) for w in windows):
            raise ValueError("Expected at least one Window")
        if len({w.key for w in windows}) != len(windows):
            raise ValueError("Duplicate window key")
        object.__setattr__(self, "windows", windows)

    @classmethod
    def event(
        cls,
        nominal_hz: float,
        *,
        window_ms: float = 100.0,
    ) -> EvaluationProtocol:
        """Use event-relative windows, with a configurable middle window."""
        width = float(window_ms)
        if not np.isfinite(width) or width <= 0:
            raise ValueError("window_ms must be finite and positive")
        windows = event_windows(nominal_hz)
        label = str(int(width)) if width.is_integer() else str(width)
        middle = Window(f"{label}ms", 0.0, width / 1000.0)
        return cls("event-v1", 1, (windows[0], middle, windows[2]))

    @classmethod
    def stationary(
        cls,
        start_s: float,
        stop_s: float,
        *,
        key: str = "stationary",
    ) -> EvaluationProtocol:
        """Use an absolute interval on the recording clock without an event."""
        return cls("stationary-v1", 1, (Window(key, start_s, stop_s),), mode="absolute")

    def resolve(self, case: EventCase) -> tuple[WindowSpan, ...]:
        """Resolve the windows once for all predictions on this case's grid."""
        if self.mode == "event" and case.event_s is None:
            raise ValueError("Event-relative protocol requires event_s")
        origin = case.event_s if self.mode == "event" else 0.0
        assert origin is not None
        return tuple(WindowSpan.resolve(w, case.fs_hz, origin) for w in self.windows)


def score(
    case: EventCase,
    frequency_hz: NDArray[np.float64],
    valid: NDArray[np.bool_],
    protocol: EvaluationProtocol,
) -> tuple[WindowScore, ...]:
    """Score a fixed prediction in declared window order without invoking a method."""
    return score_resolved(case, frequency_hz, valid, protocol.resolve(case))


def score_resolved(
    case: EventCase,
    frequency_hz: NDArray[np.float64],
    valid: NDArray[np.bool_],
    spans: tuple[WindowSpan, ...],
) -> tuple[WindowScore, ...]:
    """Score validated windows resolved once for the same recording grid."""
    y = np.asarray(frequency_hz, dtype=float)
    mask = np.asarray(valid)
    if y.shape != case.t_s.shape or mask.shape != y.shape or mask.dtype.kind != "b":
        raise ValueError("Expected one estimate and boolean per sample")
    return tuple(score_span(span, y, case.reference_hz, mask) for span in spans)


def rescore(trial: PairedTrial, protocol: EvaluationProtocol) -> PairedTrial:
    """Replace scores on a fixed trial, retaining its case and predictions."""
    if not isinstance(protocol, EvaluationProtocol):
        raise TypeError("Expected an EvaluationProtocol")
    spans = protocol.resolve(trial.case)
    predictions = tuple(
        replace(p, scores=score_resolved(trial.case, p.frequency_hz, p.valid, spans))
        for p in trial.predictions
    )
    return replace(trial, predictions=predictions)
