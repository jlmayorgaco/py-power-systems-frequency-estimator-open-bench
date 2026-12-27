"""
openfreqbench/core/config_models.py

Pydantic v2 config models + YAML loader for benchmark.yaml.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
import yaml


class BenchmarkMeta(BaseModel):
    name: str = "openfreqbench_run"
    output_dir: str = "artifacts"
    n_runs: int = Field(default=100, ge=1)
    seed_start: int = 0
    mode: int = Field(default=1, ge=1, le=5)
    plots: bool = False
    n_tune_eval: int = Field(default=5, ge=1)  # seeds used during grid-search
    # How `ofb smoke` ranks tuning candidates; see tuning.selection.
    selection_policy: Literal[
        "legacy-v1",
        "measured-support-v1",
        "measured-support-v2",
    ] = "legacy-v1"


class MCPerturbSpec(BaseModel):
    """Describes a Monte Carlo perturbation for one scenario parameter."""

    mode: Literal["rel", "abs"] = "rel"  # rel = fraction of nominal, abs = additive
    scale: float = 0.0  # std-dev of the perturbation

    model_config = {"extra": "forbid"}


class ScenarioCfg(BaseModel):
    id: str
    params: dict[str, Any] = Field(default_factory=dict)
    mc_perturbations: dict[str, MCPerturbSpec] = Field(default_factory=dict)
    plot_waveform_cycles: int | None = None  # None = show full waveform duration


class EstimatorCfg(BaseModel):
    id: str
    params: dict[str, Any] = Field(default_factory=dict)


class MetricsCfg(BaseModel):
    fs_hz: float = 10_000.0
    f_nom: float = 60.0
    warm_up_s: float = 0.10
    event_pre_s: float = Field(default=0.25, ge=0, allow_inf_nan=False)
    event_post_s: float = Field(default=2.50, ge=0, allow_inf_nan=False)
    ieee_fe_limit_mhz: float = 5.0
    ieee_rfe_limit_hzs: float = 0.1


class BenchmarkConfig(BaseModel):
    benchmark: BenchmarkMeta = Field(default_factory=BenchmarkMeta)
    scenarios: list[ScenarioCfg] = Field(default_factory=list)
    estimators: list[EstimatorCfg] = Field(default_factory=list)
    metrics: MetricsCfg = Field(default_factory=MetricsCfg)


def scenario_entries(
    scenarios: list[ScenarioCfg],
    *,
    perturbed: bool = True,
) -> list[str]:
    """Name each scenario entry of a recipe in output paths and checkpoints.

    The name is the scenario id. If one id is listed with different ``params``
    or ``mc_perturbations``, those entries get ``<id>__<hash>`` of both, which
    does not depend on the order of the recipe. Identical entries share a name.

    ``perturbed=False`` ignores ``mc_perturbations``, for runners that do not
    apply them. Without perturbations both settings give the same names.
    """
    keys = [
        json.dumps(
            (
                s if perturbed else s.model_copy(update={"mc_perturbations": {}})
            ).model_dump(include={"params", "mc_perturbations"}),
            sort_keys=True,
            default=str,
        )
        for s in scenarios
    ]
    variants: dict[str, set[str]] = {}
    for s, key in zip(scenarios, keys):
        variants.setdefault(s.id, set()).add(key)
    return [
        (
            s.id
            if len(variants[s.id]) == 1
            else f"{s.id}__{hashlib.sha256(key.encode()).hexdigest()[:8]}"
        )
        for s, key in zip(scenarios, keys)
    ]


def load_config(path: str | Path) -> BenchmarkConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return BenchmarkConfig.model_validate(raw or {})
