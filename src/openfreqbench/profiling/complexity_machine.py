"""Machine-profile aggregation and explicit CPU-clock/SPECint normalization."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from fractions import Fraction
import json
import math
from pathlib import Path
from typing import Any, Literal

import numpy as np

NormalizationBasis = Literal["cpu_clock_mhz", "specint_score"]


def calibration_throughput(samples_per_run: int, times_ns: Iterable[int]) -> Fraction:
    """Return measured samples per second over all calibration runs."""
    times = tuple(times_ns)
    if type(samples_per_run) is not int or samples_per_run <= 0 or not times:
        raise ValueError("calibration requires positive sample and run counts")
    if any(type(t) is not int or t <= 0 for t in times):
        raise ValueError("calibration requires positive integer durations")
    return Fraction(samples_per_run * len(times) * 1_000_000_000, sum(times))


def normalize_tte_by_throughput_ns(
    tte_ns: int,
    source_rate: Fraction,
    reference_rate: Fraction,
) -> dict[str, int | float | str]:
    """Scale a measured time using independent workload calibration rates."""
    if type(tte_ns) is not int or tte_ns < 0 or source_rate <= 0 or reference_rate <= 0:
        raise ValueError("expected nonnegative time and positive calibration rates")
    factor = source_rate / reference_rate
    return {
        "measured_tte_ns": tte_ns,
        "normalized_tte_ns": round(tte_ns * factor),
        "correction_factor": float(factor),
        "source_samples_per_s": float(source_rate),
        "reference_samples_per_s": float(reference_rate),
        "basis": "stationary_calibration_throughput",
        "source": "normalized_estimate",
    }


def aggregate_machine_profiles(
    profiles: Iterable[Mapping[str, Any]],
) -> dict[str, object]:
    """Aggregate non-identifying machine fields without inventing calibration data."""
    items = tuple(profiles)
    if not items:
        raise ValueError("at least one machine profile is required")
    models: Counter[str] = Counter()
    logical: list[int] = []
    physical: list[int] = []
    ram: list[int] = []
    for profile in items:
        cpu = profile.get("cpu", {})
        if not isinstance(cpu, Mapping):
            raise ValueError("machine profile cpu field must be an object")
        model = cpu.get("model")
        if isinstance(model, str) and model.strip():
            models[model.strip()] += 1
        for key, target in (("logical", logical), ("physical", physical)):
            value = cpu.get(key)
            if type(value) is int and value > 0:
                target.append(value)
        ram_value = profile.get("ram_bytes")
        if type(ram_value) is int and ram_value > 0:
            ram.append(ram_value)

    def stats(values: list[int]) -> dict[str, float | int] | None:
        if not values:
            return None
        array = np.asarray(values, dtype=np.float64)
        return {
            "count": len(values),
            "min": min(values),
            "median": float(np.median(array)),
            "max": max(values),
        }

    return {
        "profile_count": len(items),
        "cpu_model_counts": dict(sorted(models.items())),
        "logical_threads": stats(logical),
        "physical_cores": stats(physical),
        "ram_bytes": stats(ram),
        "normalization_data": "Only explicitly provided clock or SPECint values are used; none are inferred.",
    }


def export_machine_profiles(path: Path, profiles: Iterable[Mapping[str, Any]]) -> None:
    """Write profile records as new JSON and refuse to overwrite existing files."""
    records = [dict(profile) for profile in profiles]
    if not records:
        raise ValueError("at least one machine profile is required")
    text = json.dumps(records, indent=2, sort_keys=True, allow_nan=False)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(text + "\n")


def normalize_tte_ns(
    tte_ns: int,
    source_profile: Mapping[str, Any],
    reference_profile: Mapping[str, Any],
    *,
    basis: NormalizationBasis,
) -> dict[str, int | float | str]:
    """Scale observed TTE from source-machine speed to reference-machine speed.

    Corrected time = measured time x source speed / reference speed. Both
    rates must be explicitly recorded in the input profile. CPU clock is a
    coarse approximation; a benchmark score such as SPECint is preferable
    when available and measured under compatible conditions.
    """
    if type(tte_ns) is not int or tte_ns < 0:
        raise ValueError("tte_ns must be a nonnegative integer")
    if basis not in ("cpu_clock_mhz", "specint_score"):
        raise ValueError("basis must be cpu_clock_mhz or specint_score")
    source_speed = source_profile.get(basis)
    reference_speed = reference_profile.get(basis)
    if (
        not isinstance(source_speed, int | float)
        or isinstance(source_speed, bool)
        or not isinstance(reference_speed, int | float)
        or isinstance(reference_speed, bool)
        or not math.isfinite(source_speed)
        or not math.isfinite(reference_speed)
        or source_speed <= 0
        or reference_speed <= 0
    ):
        raise ValueError(f"both profiles must provide positive finite {basis}")
    factor = float(source_speed) / float(reference_speed)
    return {
        "measured_tte_ns": tte_ns,
        "normalized_tte_ns": round(tte_ns * factor),
        "correction_factor": factor,
        "basis": basis,
        "source": "normalized_estimate",
    }
