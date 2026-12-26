"""Run the registered RAEKF with its original defaults on research-v1 signals."""

from openfreqbench.estimators.registry import EstimatorRegistry


class Tracker:
    def __init__(self, fs_hz: float, nominal_hz: float) -> None:
        if (fs_hz, nominal_hz) != (10_000.0, 60.0):
            raise ValueError("This comparison fixes the 10 kHz, 60 Hz research profile")
        self.model = EstimatorRegistry.build("RAEKF", config={"fs": fs_hz})

    def update(self, v_pu: float, t_s: float) -> float | None:
        reading = self.model.update(v_pu, t_s)
        return reading.frequency_hz if reading.valid else None


def create(fs_hz: float, nominal_hz: float) -> Tracker:
    """Create independent state for each paired observation."""
    return Tracker(fs_hz, nominal_hz)
