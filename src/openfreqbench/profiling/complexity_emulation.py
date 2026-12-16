"""Opt-in synthetic TTE derived from an explicitly measured complexity fit."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import time

from openfreqbench.profiling.complexity import ComplexityFit


@dataclass(frozen=True)
class ProfiledRuntime:
    estimator: str
    input_size: int
    base_tte_ns: int
    factor: float
    synthetic_tte_ns: int
    source: str = "synthetic"
    profile_source: str = "measured"

    def as_dict(self) -> dict[str, str | int | float]:
        return asdict(self)


def apply_runtime_profile(
    profile: ComplexityFit,
    input_size: int,
    *,
    factor: float = 1.0,
    use_profile: bool = True,
    real_sleep: bool = False,
) -> ProfiledRuntime | None:
    """Scale a measured fit into synthetic TTE; optionally sleep for that time.

    This never returns measured runtime. Sleeping is disabled by default and
    requires an explicit ``real_sleep=True`` as well as ``use_profile=True``.
    Synthetic calibration fits are rejected to prevent recursive emulation.
    """
    if not use_profile:
        return None
    if profile.source != "measured":
        raise ValueError("runtime emulation requires a measured source profile")
    if type(input_size) is not int or input_size <= 0:
        raise ValueError("input_size must be a positive integer")
    if not math.isfinite(factor) or factor < 0:
        raise ValueError("factor must be finite and nonnegative")
    predicted = profile.slope_ns_per_sample * input_size + profile.intercept_ns
    if not math.isfinite(predicted) or predicted < 0:
        raise ValueError("measured profile predicts an invalid TTE at this input size")
    base = round(predicted)
    synthetic = round(base * factor)
    if real_sleep and synthetic:
        time.sleep(synthetic / 1_000_000_000)
    return ProfiledRuntime(profile.estimator, input_size, base, factor, synthetic)
