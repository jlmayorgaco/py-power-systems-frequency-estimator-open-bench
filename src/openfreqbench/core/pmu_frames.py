"""Immutable JSON-ready frames exchanged by local co-simulation components."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math


def _samples(values: Sequence[float]) -> tuple[float, ...]:
    result = tuple(float(value) for value in values)
    if not result or any(not math.isfinite(value) for value in result):
        raise ValueError("samples must be a nonempty finite numeric sequence")
    return result


def _timestamp(value: float, field: str) -> float:
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"{field} must be finite and nonnegative seconds")
    return result


@dataclass(frozen=True)
class PMU_Input:
    """Reference timestamp in seconds, immutable sample tuple, optional delivery time."""

    timestamp: float
    samples: tuple[float, ...]
    t_delivery: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "timestamp", _timestamp(self.timestamp, "timestamp"))
        object.__setattr__(self, "samples", _samples(self.samples))
        if self.t_delivery is not None:
            object.__setattr__(
                self,
                "t_delivery",
                _timestamp(self.t_delivery, "t_delivery"),
            )


@dataclass(frozen=True)
class PMU_Output:
    """Estimator result at its input reference time and optional delivery time."""

    timestamp: float
    samples: tuple[float, ...]
    t_delivery: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "timestamp", _timestamp(self.timestamp, "timestamp"))
        object.__setattr__(self, "samples", _samples(self.samples))
        if self.t_delivery is not None:
            object.__setattr__(
                self,
                "t_delivery",
                _timestamp(self.t_delivery, "t_delivery"),
            )
