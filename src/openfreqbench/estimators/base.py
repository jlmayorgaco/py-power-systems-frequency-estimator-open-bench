"""Frame-oriented SDK. Sample-oriented estimators retain the BaseEstimator contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
import logging
import math

from openfreqbench.core.pmu_frames import PMU_Input, PMU_Output
from openfreqbench.profiling.timing import measure


class EstimatorBase(ABC):
    """Configure once, reset between traces and process one complete frame per update."""

    def __init__(self) -> None:
        self._configured = False
        self.fs_hz = 0.0
        self.nominal_hz = 0.0
        self.window_size = 0
        self.alg_latency_s = 0.0

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_configured", False) and name not in vars(self):
            raise AttributeError(f"Unknown estimator state after configuration: {name}")
        object.__setattr__(self, name, value)

    def configure(
        self,
        *,
        fs_hz: float,
        window_size: int,
        nominal_hz: float = 60.0,
    ) -> None:
        if type(window_size) is not int or window_size < 8:
            raise ValueError("Expected at least eight samples per frame")
        if not math.isfinite(fs_hz) or not 0 < nominal_hz < fs_hz / 2:
            raise ValueError("Nominal frequency must be inside the Nyquist interval")
        self.fs_hz = float(fs_hz)
        self.nominal_hz = float(nominal_hz)
        self.window_size = window_size
        self.alg_latency_s = (window_size - 1) / (2 * fs_hz)
        self.reset()
        self._configured = True

    def reset(self) -> None:
        """Clear any method-specific state. Stateless spectral estimators need no reset."""
        return None

    def update(self, frame: PMU_Input) -> PMU_Output:
        """Validate one window whose timestamp refers to its midpoint."""
        self.validate_frame(frame)
        return self.estimate(frame)

    def validate_frame(self, frame: PMU_Input) -> None:
        if not self._configured:
            raise RuntimeError("Configure the estimator before processing a frame")
        if len(frame.samples) != self.window_size:
            raise ValueError(f"Expected {self.window_size} input samples")

    @abstractmethod
    def estimate(self, frame: PMU_Input) -> PMU_Output:
        """Return a finite frequency in samples[0] or raise a diagnostic exception."""


@dataclass(frozen=True)
class FrameMeasurement:
    output: PMU_Output
    t_wall_ns: int
    t_cpu_ns: int


def profile_frame(
    estimator: EstimatorBase,
    frame: PMU_Input,
    *,
    resource_hook: Callable[[FrameMeasurement], None] | None = None,
) -> FrameMeasurement:
    """Opt-in external timing. The estimator sees no clock, reference or profiling callbacks."""
    result = measure(estimator.update, frame)
    record = FrameMeasurement(result.result, result.t_wall_ns, result.t_cpu_ns)
    if resource_hook is not None:
        resource_hook(record)
    logging.getLogger(__name__).debug(
        "Frame %s wall_ns=%d cpu_ns=%d delivery_s=%s",
        type(estimator).__name__,
        record.t_wall_ns,
        record.t_cpu_ns,
        record.output.t_delivery,
    )
    return record
