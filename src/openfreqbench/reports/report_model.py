"""Portable scientific report data derived from stored prediction records."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any

from matplotlib.figure import Figure


@dataclass(frozen=True)
class MetricRow:
    seed: int
    method: str
    window: str
    rmse_hz: float | None
    valid: int
    expected: int
    status: str

    def __post_init__(self) -> None:
        if (
            not self.method.strip()
            or not self.window.strip()
            or not self.status.strip()
        ):
            raise ValueError("Missing score identity")
        if not 0 <= self.valid <= self.expected:
            raise ValueError("Invalid coverage")
        if self.rmse_hz is not None and (
            not math.isfinite(self.rmse_hz) or self.rmse_hz < 0
        ):
            raise ValueError("Expected finite nonnegative RMSE or None")


@dataclass(frozen=True)
class ReportFigure:
    caption: str
    figure: Figure

    def __post_init__(self) -> None:
        if not self.caption.strip() or not isinstance(self.figure, Figure):
            raise ValueError("Expected a labelled Matplotlib figure")


@dataclass(frozen=True)
class ReportModel:
    experiment_id: str
    plan_sha256: str
    scenario: str
    configuration: dict[str, Any]
    seeds: tuple[int, ...]
    rows: tuple[MetricRow, ...]
    figures: tuple[ReportFigure, ...]

    def __post_init__(self) -> None:
        if not self.experiment_id.strip() or not self.scenario.strip():
            raise ValueError("Missing experiment or scenario")
        if len(self.plan_sha256) != 64 or set(self.plan_sha256) - set(
            "0123456789abcdef",
        ):
            raise ValueError("Invalid plan digest")
        if not self.seeds or len(set(self.seeds)) != len(self.seeds):
            raise ValueError("Expected distinct seeds")
        keys = {(r.seed, r.method, r.window) for r in self.rows}
        if len(keys) != len(self.rows) or {r.seed for r in self.rows} - set(self.seeds):
            raise ValueError("Duplicate or unplanned observation")
        json.dumps(self.configuration, allow_nan=False)
