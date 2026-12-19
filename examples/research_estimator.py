"""Standalone streaming example using interpolated positive zero crossings.

The first estimate requires two rising crossings. The estimate describes the
preceding crossing interval and is held until the next crossing. Harmonics,
noise and missing crossings can affect the result.
"""


class PositiveCrossings:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.previous: tuple[float, float] | None = None
        self.crossing: float | None = None
        self.frequency: float | None = None

    def update(self, v_pu: float, t_s: float) -> float | None:
        if self.previous is not None:
            previous_v, previous_t = self.previous
            if previous_v < 0 <= v_pu:
                crossing = previous_t + (t_s - previous_t) * (
                    -previous_v / (v_pu - previous_v)
                )
                if self.crossing is not None:
                    self.frequency = 1.0 / (crossing - self.crossing)
                self.crossing = crossing
        self.previous = (v_pu, t_s)
        return self.frequency


def create(fs_hz: float, nominal_hz: float) -> PositiveCrossings:
    return PositiveCrossings()
