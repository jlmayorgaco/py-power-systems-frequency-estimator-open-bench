"""Native freshness declarations of the methods that estimate by frames (#343).

An estimator states in ``freshness`` what its last output is and which samples
formed it. ``adapters.freshness`` turns that into an ``output-freshness-v1``
state with clocks. Declaring never changes a frequency or a mask.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

import numpy as np

from openfreqbench.estimators.common.validity import oscillates

Event = Literal["new", "same", "default", "withdrawn"]


@dataclass(frozen=True)
class Declared:
    """What an output is, and which samples formed it.

    ``same`` repeats the last new value. ``default`` depends on no sample.
    A new value was formed ``lag_samples`` ago from the last
    ``support_samples`` samples at that time.
    """

    event: Event
    lag_samples: int = 0
    support_samples: int = 1


class FrameFreshness:
    """Event of the last output of a method that holds between frames.

    ``zero_ends`` marks a window whose first and last weights are exactly zero,
    as in ``np.hanning``. The sample that completes the frame then has no effect
    on the value, so the newest data are one sample older.
    """

    def __init__(self, window_size: int, *, zero_ends: bool = False) -> None:
        self._lag = int(zero_ends)
        self._support = max(1, window_size - 2 * self._lag)
        self.declared = Declared("default")

    def hold(self) -> None:
        """Start an output that repeats the last frame unless one is evaluated."""
        if self.declared.event == "new":
            self.declared = Declared("same")

    def frame(self, samples: Iterable[float], own: bool, accepted: bool = True) -> None:
        """Record an evaluated frame.

        ``own`` is False for a fallback value. A support that is constant or not
        finite determines no frequency either. ``accepted`` is False when the
        validity policy withdraws an estimate of its own.
        """
        values = np.fromiter(samples, dtype=float)
        support = values[self._lag : values.size - self._lag]
        if not own or not support.size or not oscillates(support):
            self.declared = Declared("default")
        elif not accepted:
            self.declared = Declared("withdrawn")
        else:
            self.declared = Declared("new", self._lag, self._support)
