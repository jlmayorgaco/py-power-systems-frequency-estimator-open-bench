"""Validated envelopes for comparing declared resource constraints."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
import yaml

from openfreqbench.application.identity import digest

BudgetKey = Literal["window_s", "latency_ms_p95", "rss_peak_mb"]
Limit = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Positive = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


class _Schema(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )

    @property
    def sha256(self) -> str:
        return digest(self.model_dump(mode="json", exclude_unset=True))


class Budgets(_Schema):
    """An omitted budget is disabled. An explicit zero is a binding constraint."""

    window_s: Limit = 0
    latency_ms_p95: Limit = 0
    rss_peak_mb: Limit = 0
    ignore_missing: tuple[BudgetKey, ...] = ()


class ScenarioConfig(_Schema):
    id: str = Field(min_length=1)
    fs_hz: Positive
    duration_s: Positive
    nominal_hz: Positive
    seed: int = Field(ge=0, strict=True)
    parameters: dict[str, float | str | bool] = Field(default_factory=dict)


class SuiteConfig(_Schema):
    name: str = Field(min_length=1)
    scenarios: tuple[ScenarioConfig, ...] = Field(min_length=1)
    budgets: Budgets

    @property
    def latency_budget(self) -> float | None:
        return (
            self.budgets.latency_ms_p95
            if "latency_ms_p95" in self.budgets.model_fields_set
            else None
        )

    @property
    def memory_budget(self) -> float | None:
        return (
            self.budgets.rss_peak_mb
            if "rss_peak_mb" in self.budgets.model_fields_set
            else None
        )


def load_suite(path: Path) -> SuiteConfig:
    """Reject duplicate YAML keys. Include the file and source line on errors."""
    path = Path(path)
    text = path.read_text(encoding="utf8")

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(
            self,
            node: yaml.MappingNode,
            deep: bool = False,
        ) -> dict[Any, Any]:
            result = super().construct_mapping(node, deep=deep)
            if len(result) != len(node.value):
                raise ValueError(f"{path}:{node.start_mark.line+1}: duplicate key")
            return result

    try:
        raw = yaml.load(text, Loader=UniqueLoader)
        return SuiteConfig.model_validate(raw)
    except ValidationError as exc:
        location = exc.errors()[0]["loc"]
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        for key in location:
            if isinstance(node, yaml.MappingNode):
                node = next((v for k, v in node.value if k.value == key), node)
            elif (
                isinstance(node, yaml.SequenceNode)
                and isinstance(key, int)
                and key < len(node.value)
            ):
                node = node.value[key]
        line = node.start_mark.line + 1 if node is not None else 1
        raise ValueError(f"{path}:{line}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: {exc}") from exc
