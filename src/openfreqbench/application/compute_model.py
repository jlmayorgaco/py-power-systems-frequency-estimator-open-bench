"""Local deterministic compute-cost effects applied outside estimators."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
import math
import time
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

JitterDistribution = Literal["none", "normal", "uniform"]


@dataclass(frozen=True)
class ComputeModelConfig:
    """Virtual processing effects, all durations in integer nanoseconds."""

    deadtime_ns: int = 0
    jitter_distribution: JitterDistribution = "none"
    jitter_sigma_ns: float = 0.0
    jitter_amplitude_ns: float = 0.0
    throttle_factor: float = 1.0
    sleep_ns: int = 0
    fast_mode: bool = True
    seed: int | None = None

    def __post_init__(self) -> None:
        if type(self.deadtime_ns) is not int or self.deadtime_ns < 0:
            raise ValueError(
                f"deadtime_ns={self.deadtime_ns!r} must be a nonnegative integer",
            )
        if self.jitter_distribution not in ("none", "normal", "uniform"):
            raise ValueError(
                f"jitter_distribution={self.jitter_distribution!r} is unsupported; expected none, normal, or uniform",
            )
        for name, value in (
            ("jitter_sigma_ns", self.jitter_sigma_ns),
            ("jitter_amplitude_ns", self.jitter_amplitude_ns),
        ):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name}={value!r} must be finite and nonnegative")
        if (
            type(self.throttle_factor) not in (int, float)
            or not math.isfinite(self.throttle_factor)
            or self.throttle_factor < 1
        ):
            raise ValueError(
                f"throttle_factor={self.throttle_factor!r} must be finite and at least 1",
            )
        if type(self.sleep_ns) is not int or self.sleep_ns < 0:
            raise ValueError(
                f"sleep_ns={self.sleep_ns!r} must be a nonnegative integer",
            )
        if type(self.fast_mode) is not bool:
            raise ValueError(f"fast_mode={self.fast_mode!r} must be boolean")
        if self.seed is not None and (type(self.seed) is not int or self.seed < 0):
            raise ValueError(f"seed={self.seed!r} must be a nonnegative integer")


@dataclass(frozen=True)
class ComputeResult:
    measured_tte_ns: int
    after_deadtime_ns: int
    jitter_ns: int
    after_throttle_ns: int
    sleep_added_ns: int
    effective_tte_ns: int


class ComputeModel:
    """Composable pipeline: measured TTE → deadtime → jitter → throttle → sleep."""

    def __init__(
        self,
        config: ComputeModelConfig,
        *,
        rng: np.random.Generator | None = None,
    ) -> None:
        self.config = config
        if rng is not None and config.seed is not None:
            raise ValueError("Supply either config.seed or rng, not both")
        self._rng = rng if rng is not None else np.random.default_rng(config.seed)

    def apply(
        self,
        measured_tte_ns: int,
        *,
        real_sleep: bool = False,
    ) -> ComputeResult:
        if type(measured_tte_ns) is not int or measured_tte_ns < 0:
            raise ValueError("measured_tte_ns must be a nonnegative integer")
        config = self.config
        after_deadtime = measured_tte_ns + config.deadtime_ns
        if config.jitter_distribution == "normal":
            jitter = round(float(self._rng.normal(0.0, config.jitter_sigma_ns)))
        elif config.jitter_distribution == "uniform":
            jitter = round(
                float(
                    self._rng.uniform(
                        -config.jitter_amplitude_ns,
                        config.jitter_amplitude_ns,
                    ),
                ),
            )
        else:
            jitter = 0
        after_jitter = max(0, after_deadtime + jitter)
        after_throttle = round(after_jitter * config.throttle_factor)
        sleep_added = 0 if config.fast_mode else config.sleep_ns
        if sleep_added and real_sleep:
            time.sleep(sleep_added / 1_000_000_000.0)
        return ComputeResult(
            measured_tte_ns,
            after_deadtime,
            jitter,
            after_throttle,
            sleep_added,
            after_throttle + sleep_added,
        )

    def apply_batch(
        self,
        measured_tte_ns: Sequence[int] | NDArray[np.integer[Any]],
    ) -> NDArray[np.int64]:
        raw = np.asarray(measured_tte_ns)
        if raw.ndim != 1 or raw.dtype.kind not in "iu" or np.any(raw < 0):
            raise ValueError("measured_tte_ns must be a nonnegative integer vector")
        if (
            raw.size
            and int(np.max(raw)) + self.config.deadtime_ns > np.iinfo(np.int64).max
        ):
            raise ValueError("TTE plus deadtime exceeds int64 nanoseconds")
        values = raw.astype(np.int64, copy=True) + self.config.deadtime_ns
        config = self.config
        if config.jitter_distribution == "normal":
            jitter = np.rint(
                self._rng.normal(0.0, config.jitter_sigma_ns, size=values.size),
            ).astype(np.int64)
            values += jitter
        elif config.jitter_distribution == "uniform":
            jitter = np.rint(
                self._rng.uniform(
                    -config.jitter_amplitude_ns,
                    config.jitter_amplitude_ns,
                    size=values.size,
                ),
            ).astype(np.int64)
            values += jitter
        np.maximum(values, 0, out=values)
        values = np.rint(values * config.throttle_factor).astype(np.int64)
        if not config.fast_mode:
            values += config.sleep_ns
        return np.asarray(values, dtype=np.int64)

    def to_dict(self) -> dict[str, object]:
        return asdict(self.config)


def apply(
    model_cfg: ComputeModelConfig,
    measured_tte_ns: int,
    *,
    rng: np.random.Generator | None = None,
    real_sleep: bool = False,
) -> ComputeResult:
    """Single-call entrypoint for the canonical modeled-TTE composition."""
    return ComputeModel(model_cfg, rng=rng).apply(
        measured_tte_ns,
        real_sleep=real_sleep,
    )
