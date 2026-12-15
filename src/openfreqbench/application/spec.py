"""A resolved, immutable experiment. No YAML, registry lookups or file paths."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

from openfreqbench.application.protocol import EvaluationProtocol

Scalar = str | int | float | None


@dataclass(frozen=True)
class MethodSpec:
    id: str
    variant: str
    parameters: tuple[tuple[str, Scalar], ...]


@dataclass(frozen=True)
class ExperimentSpec:
    experiment_id: str
    scenario_id: str
    parameters: tuple[tuple[str, Scalar], ...]
    methods: tuple[MethodSpec, ...]
    master_seed: int
    seeds: tuple[int, ...]
    protocol: EvaluationProtocol
    engine: Literal["python", "native"]
    workers: int
    schema_version: int = 1

    @property
    def evaluations(self) -> int:
        return len(self.methods) * len(self.seeds)

    @property
    def rows(self) -> int:
        return self.evaluations * len(self.protocol.windows)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "experiment_id": self.experiment_id,
            "scenario": {"id": self.scenario_id, "parameters": dict(self.parameters)},
            "methods": [
                {"id": m.id, "variant": m.variant, "parameters": dict(m.parameters)}
                for m in self.methods
            ],
            "master_seed": self.master_seed,
            "seeds": list(self.seeds),
            "runs": len(self.seeds),
            "evaluations": self.evaluations,
            "rows": self.rows,
            "protocol": asdict(self.protocol),
            "engine": self.engine,
            "workers": self.workers,
        }
