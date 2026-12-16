"""Paired ATLAS severity sweeps over reserved test seeds."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import math
from typing import Any

from openfreqbench.application.paired import (
    BlockMethod,
    EventCase,
    Method,
    PairedTrial,
    run_paired,
)
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.stats.paired_bootstrap import bootstrap_rows
from openfreqbench.tuning.protocol import TuningProtocol


@dataclass(frozen=True)
class AtlasDesign:
    """Physical severity magnitudes and both perturbation signs."""

    parameter: str
    unit: str
    magnitudes: tuple[float, ...]
    signs: tuple[int, ...]
    tuning_protocol: TuningProtocol
    search_space: tuple[tuple[str, tuple[int | float | str, ...]], ...]

    def __post_init__(self) -> None:
        if not self.parameter.strip() or not self.unit.strip():
            raise ValueError("ATLAS requires an explicit physical parameter and unit")
        if not self.magnitudes or any(
            not math.isfinite(x) or x <= 0 for x in self.magnitudes
        ):
            raise ValueError("Severity magnitudes must be positive and finite")
        if len(set(self.magnitudes)) != len(self.magnitudes):
            raise ValueError("Duplicate severity magnitude")
        if self.signs != (-1, 1):
            raise ValueError("ATLAS requires both ordered signs (-1, +1)")

    @classmethod
    def create(
        cls,
        *,
        parameter: str,
        unit: str,
        magnitudes: Sequence[float],
        tuning_protocol: TuningProtocol,
    ) -> AtlasDesign:
        return cls(
            parameter,
            unit,
            tuple(float(value) for value in magnitudes),
            (-1, 1),
            tuning_protocol,
            tuning_protocol.search_space,
        )

    @property
    def test_seeds(self) -> tuple[int, ...]:
        return self.tuning_protocol.confirm_space(dict(self.search_space))

    @property
    def planned_cases(self) -> int:
        return len(self.magnitudes) * len(self.signs) * len(self.test_seeds)

    def point_key(self, signed_magnitude: float) -> str:
        return f"{self.parameter}={signed_magnitude:g} {self.unit}"


@dataclass(frozen=True)
class AtlasCase:
    magnitude: float
    sign: int
    trial: PairedTrial

    @property
    def signed_severity(self) -> float:
        return self.magnitude * self.sign


@dataclass(frozen=True)
class AtlasIdentity:
    parameter: str
    unit: str
    signed_severity: float
    seed: int
    scenario_id: str
    signal_sha256: str
    method_id: str
    backend: str | None
    status: str
    valid_samples: int
    expected_samples: int


@dataclass(frozen=True)
class AtlasResult:
    design: AtlasDesign
    protocol: EvaluationProtocol
    methods: tuple[str, ...]
    cases: tuple[AtlasCase, ...]

    @property
    def identities(self) -> tuple[AtlasIdentity, ...]:
        records: list[AtlasIdentity] = []
        for item in self.cases:
            trial = item.trial
            predictions = {p.method_id: p for p in trial.predictions}
            failures = {failure.method_id: failure for failure in trial.failures}
            if trial.case.seed != item.trial.case.seed:
                raise ValueError("ATLAS trial seed mismatch")
            if trial.signal_sha256 != trial.case.signal_sha256():
                raise ValueError("ATLAS signal hash mismatch")
            for method_id in self.methods:
                prediction = predictions.get(method_id)
                failure = failures.get(method_id)
                if prediction is not None:
                    status = (
                        "ok"
                        if all(score.status == "ok" for score in prediction.scores)
                        else "partial"
                    )
                    backend = prediction.backend
                    coverage = int(prediction.valid.sum())
                else:
                    status = (
                        f"failed:{failure.kind}" if failure is not None else "missing"
                    )
                    backend = None
                    coverage = 0
                records.append(
                    AtlasIdentity(
                        self.design.parameter,
                        self.design.unit,
                        item.signed_severity,
                        trial.case.seed,
                        trial.case.scenario_id,
                        trial.signal_sha256,
                        method_id,
                        backend,
                        status,
                        coverage,
                        trial.case.t_s.size,
                    ),
                )
        return tuple(records)


def run_atlas(
    design: AtlasDesign,
    source: Callable[[float, int], EventCase],
    methods: Sequence[Method | BlockMethod],
    *,
    protocol: EvaluationProtocol,
) -> AtlasResult:
    """Resolve reserved test seeds, build one case per point/seed, and run paired methods."""
    test_seeds = design.test_seeds
    method_ids = tuple(method.name for method in methods)
    if len(method_ids) < 2 or len(set(method_ids)) != len(method_ids):
        raise ValueError("ATLAS requires at least two distinctly named methods")
    cases = []
    for magnitude in design.magnitudes:
        for sign in design.signs:
            signed = magnitude * sign
            for seed in test_seeds:

                def source_for_seed(
                    requested_seed: int,
                    severity: float = signed,
                ) -> EventCase:
                    return source(severity, requested_seed)

                trial = next(
                    run_paired(
                        source_for_seed,
                        methods,
                        [seed],
                        protocol=protocol,
                        continue_on_failure=True,
                    ),
                )
                cases.append(AtlasCase(magnitude, sign, trial))
    result = AtlasResult(design, protocol, method_ids, tuple(cases))
    _ = result.identities
    return result


def contrast_atlas_rows(
    rows: Sequence[Mapping[str, Any]],
    seeds: Sequence[int],
    methods: tuple[str, str],
    *,
    bootstrap_seed: int = 42,
    n_resamples: int = 2000,
) -> dict[str, dict[str, Any]]:
    """Bootstrap seed-paired run differences; incompatible hashes are excluded."""
    if any(seed not in seeds for seed in (int(row["seed"]) for row in rows)):
        raise ValueError("ATLAS contrast contains a seed outside the reserved test set")
    return bootstrap_rows(
        rows,
        seeds,
        seed=bootstrap_seed,
        n_resamples=n_resamples,
        methods=methods,
    )


def contrast_atlas(
    result: AtlasResult,
    methods: tuple[str, str],
    *,
    bootstrap_seed: int = 42,
    n_resamples: int = 2000,
) -> dict[str, dict[str, Any]]:
    """Aggregate each severity/sign/window separately, retaining failures and coverage."""
    if (
        any(method not in result.methods for method in methods)
        or len(set(methods)) != 2
    ):
        raise ValueError("Contrast methods are incompatible with this ATLAS result")
    seeds = result.design.test_seeds
    rows: list[dict[str, Any]] = []
    for item in result.cases:
        trial = item.trial
        point = result.design.point_key(item.signed_severity)
        predictions = {
            prediction.method_id: prediction for prediction in trial.predictions
        }
        score_keys = {
            score.key for prediction in trial.predictions for score in prediction.scores
        }
        if not score_keys:
            score_keys = {
                span.window.key for span in result.protocol.resolve(trial.case)
            }
        for method in methods:
            prediction = predictions.get(method)
            for key in score_keys:
                score = (
                    next((s for s in prediction.scores if s.key == key), None)
                    if prediction
                    else None
                )
                failure = next(
                    (f for f in trial.failures if f.method_id == method),
                    None,
                )
                rows.append(
                    {
                        "seed": trial.case.seed,
                        "key": f"{point}:{key}",
                        "method": method,
                        "scenario": trial.case.scenario_id,
                        "signal_sha256": trial.signal_sha256,
                        "status": (
                            score.status
                            if score is not None
                            else (failure.kind if failure else "missing")
                        ),
                        "rmse_hz": score.rmse_hz if score is not None else None,
                    },
                )
    return contrast_atlas_rows(
        rows,
        seeds,
        methods,
        bootstrap_seed=bootstrap_seed,
        n_resamples=n_resamples,
    )
