"""Frozen separation of tuning, validation, and confirmatory test data."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import prod

from openfreqbench.application.identity import digest


@dataclass(frozen=True)
class TuningProtocol:
    """Immutable experiment plan whose search space is frozen before evaluation."""

    tuning_seeds: tuple[int, ...]
    validation_seeds: tuple[int, ...]
    test_seeds: tuple[int, ...]
    search_space: tuple[tuple[str, tuple[int | float | str, ...]], ...]
    objective: str
    budget: int
    fs_hz: float
    purpose: str = "confirmatory"

    def __post_init__(self) -> None:
        groups = (self.tuning_seeds, self.validation_seeds, self.test_seeds)
        if any(not group for group in groups):
            raise ValueError("Tuning, validation, and test seeds must be nonempty")
        flattened = [seed for group in groups for seed in group]
        if any(type(seed) is not int or seed < 0 for seed in flattened):
            raise ValueError("Seeds must be nonnegative integers")
        if len(flattened) != len(set(flattened)):
            raise ValueError("Tuning, validation, and test seeds must be disjoint")
        if not self.objective.strip() or self.budget <= 0 or self.fs_hz <= 0:
            raise ValueError("Expected objective, positive budget, and sampling rate")
        if not self.search_space or any(
            not name or not values for name, values in self.search_space
        ):
            raise ValueError("Search space must contain nonempty parameter grids")
        if len({name for name, _ in self.search_space}) != len(self.search_space):
            raise ValueError("Duplicate search-space parameter")
        if self.budget < self.combinations:
            raise ValueError("Budget cannot be smaller than the declared search space")

    @classmethod
    def freeze(
        cls,
        *,
        tuning_seeds: Sequence[int],
        validation_seeds: Sequence[int],
        test_seeds: Sequence[int],
        search_space: Mapping[str, Sequence[int | float | str]],
        objective: str,
        budget: int,
        fs_hz: float,
        purpose: str = "confirmatory",
    ) -> TuningProtocol:
        """Copy mappings/sequences into a stable, sorted immutable representation."""
        frozen_space = tuple(
            (name, tuple(values)) for name, values in sorted(search_space.items())
        )
        return cls(
            tuple(tuning_seeds),
            tuple(validation_seeds),
            tuple(test_seeds),
            frozen_space,
            objective,
            budget,
            float(fs_hz),
            purpose,
        )

    @property
    def combinations(self) -> int:
        return prod(len(values) for _, values in self.search_space)

    @property
    def fingerprint(self) -> str:
        return digest(
            {
                "schema": "tuning-protocol-v1",
                "tuning_seeds": self.tuning_seeds,
                "validation_seeds": self.validation_seeds,
                "test_seeds": self.test_seeds,
                "search_space": self.search_space,
                "objective": self.objective,
                "budget": self.budget,
                "fs_hz": self.fs_hz,
                "purpose": self.purpose,
            },
        )

    def confirm_space(
        self,
        search_space: Mapping[str, Sequence[int | float | str]],
    ) -> tuple[int, ...]:
        """Return test seeds only when the confirmatory space matches the frozen one."""
        candidate = tuple(
            (name, tuple(values)) for name, values in sorted(search_space.items())
        )
        if candidate != self.search_space:
            raise ValueError("Search space changed after protocol freeze")
        if self.purpose != "confirmatory":
            raise ValueError(
                "Diagnostic tuning protocols cannot authorize confirmation",
            )
        return self.test_seeds


def p03_diagnostic_protocol(
    search_space: Mapping[str, Sequence[int | float | str]],
    *,
    validation_seeds: Sequence[int],
    test_seeds: Sequence[int],
    objective: str = "RMSE_HZ",
) -> TuningProtocol:
    """Declare P03's seed-42, 10 kHz, 2700-point EKF sensitivity diagnostic."""
    protocol = TuningProtocol.freeze(
        tuning_seeds=(42,),
        validation_seeds=validation_seeds,
        test_seeds=test_seeds,
        search_space=search_space,
        objective=objective,
        budget=2700,
        fs_hz=10_000.0,
        purpose="diagnostic-p03",
    )
    if protocol.combinations != 2700:
        raise ValueError("P03 diagnostic requires exactly 2700 configurations")
    return protocol
