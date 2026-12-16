"""Strict study recipes. The recipe never selects an executable library path."""

from __future__ import annotations

from dataclasses import asdict
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
import yaml

from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.application.spec import ExperimentSpec, MethodSpec
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


class _Loader(yaml.SafeLoader):
    def construct_mapping(
        self,
        node: yaml.MappingNode,
        deep: bool = False,
    ) -> dict[Any, Any]:
        result = super().construct_mapping(node, deep=deep)
        if len(node.value) != len(result):
            raise ValueError("Duplicate YAML key")
        return dict(result)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class _Method(_Strict):
    id: Literal["ZeroCrossing", "EKF_Freq"]
    variant: Literal["default"] = "default"


class _Scenario(_Strict):
    id: Literal["IBR_Fault_v1"]
    parameters: dict[str, float | str | None] = Field(default_factory=dict)


class _Recipe(_Strict):
    schema_version: int
    experiment_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    scenario: _Scenario
    methods: list[_Method]
    master_seed: int = Field(ge=0)
    runs: int = Field(gt=0)
    protocol: Literal["event-v1"]
    window_ms: int = Field(default=100, gt=0)
    engine: Literal["python", "native", "auto"] = "auto"
    workers: int | None = Field(default=None, gt=0)


def load_recipe(
    path: Path,
    *,
    library: Path | None = None,
    engine: str | None = None,
    workers: int | None = None,
    runs: int | None = None,
    master_seed: int | None = None,
) -> ExperimentSpec:
    """Resolve defaults and reject incompatible configurations before signal creation."""
    raw = yaml.load(Path(path).read_text(encoding="utf-8-sig"), Loader=_Loader)
    recipe = _Recipe.model_validate(raw)
    overrides = {
        "engine": engine,
        "workers": workers,
        "runs": runs,
        "master_seed": master_seed,
    }
    recipe = _Recipe.model_validate(
        {
            **recipe.model_dump(),
            **{k: v for k, v in overrides.items() if v is not None},
        },
    )
    if recipe.schema_version != 1:
        raise ValueError("Unsupported schema_version (expected 1)")
    names = [m.id for m in recipe.methods]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate method ID")
    if set(names) != {"ZeroCrossing", "EKF_Freq"}:
        raise ValueError("The IBR comparison requires ZeroCrossing and EKF_Freq")
    params = recipe.scenario.parameters
    defaults = asdict(IbrFaultV1())
    for key, value in params.items():
        if key not in defaults or key == "seed":
            raise ValueError(f"Unknown scenario parameter: {key}")
        if (
            key != "mode"
            and not isinstance(value, float)
            and not (key in ("post_hz", "rocof_hz_s") and value is None)
        ):
            raise ValueError(f"Expected a number for {key}")
    scenario = IbrFaultV1.from_parameters(params)
    if scenario.nominal_hz != 60:
        raise ValueError("Both reference estimators require 60 Hz nominal")
    if (
        not scenario.event_s
        < round(scenario.fs_hz * scenario.duration_s) / scenario.fs_hz
    ):
        raise ValueError("Event outside sampled recording")
    resolved = asdict(scenario)
    resolved.pop("seed")
    selected = recipe.engine
    if selected == "auto":
        selected = "native" if library is not None else "python"
    if selected == "native" and (library is None or not library.is_file()):
        raise ValueError("Native engine needs --library or OFB_NATIVE_LIBRARY")
    count = recipe.workers or (4 if selected == "native" else 1)
    if selected == "python" and count != 1:
        raise ValueError("Parallel workers require the native engine")
    seeds = tuple(SeedSchedule(recipe.master_seed, recipe.runs).seeds())
    if len(set(seeds)) != len(seeds):
        raise ValueError("Duplicate seed in schedule")
    methods = []
    for method in recipe.methods:
        config = EstimatorRegistry.get(method.id).default_config()
        config["fs"] = scenario.fs_hz
        methods.append(
            MethodSpec(method.id, method.variant, tuple(sorted(config.items()))),
        )
    return ExperimentSpec(
        recipe.experiment_id,
        scenario.scenario_id,
        tuple(sorted(resolved.items())),
        tuple(methods),
        recipe.master_seed,
        seeds,
        EvaluationProtocol.event(scenario.nominal_hz, window_ms=recipe.window_ms),
        selected,
        min(count, recipe.runs, os.cpu_count() or 1),
    )
