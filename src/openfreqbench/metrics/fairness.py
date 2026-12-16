"""Inclusive resource budget checks on measured, compatible estimator summaries."""

from __future__ import annotations

from dataclasses import dataclass
import logging

import numpy as np
import pandas as pd

from openfreqbench.scenarios.suite import Budgets

UNITS = {"window_s": "s", "latency_ms_p95": "ms", "rss_peak_mb": "MB"}
GUIDE = "https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/codex/openfreqbench-relaunch/docs/guide/dev/fairness.md#resource-budgets"


@dataclass(frozen=True)
class FairnessResult:
    passed: bool
    reasons: list[str]
    details: pd.DataFrame

    def as_dict(self) -> dict[str, object]:
        return {"pass": self.passed, "reasons": self.reasons, "details": self.details}


def evaluate_fairness(summary_df: pd.DataFrame, budgets: Budgets) -> FairnessResult:
    """Compare one row per estimator and scenario without discarding failed observations."""
    if summary_df.empty or not summary_df.columns.is_unique:
        raise ValueError("Expected a nonempty summary with unique columns")
    active = set(UNITS) & budgets.model_fields_set
    if not active:
        raise ValueError("At least one explicit budget is required")
    data = summary_df.copy().reset_index(drop=True)
    reasons = pd.Series("", index=data.index, dtype="string")
    applied = np.zeros(len(data), dtype=np.int64)
    for metric, unit in UNITS.items():
        values = pd.to_numeric(
            data.get(metric, pd.Series(np.nan, index=data.index)),
            errors="coerce",
        ).astype(float)
        data[metric] = values
        if metric not in active:
            continue
        threshold = float(getattr(budgets, metric))
        finite = np.isfinite(values)
        applied += finite.to_numpy(dtype=np.int64)
        missing = ~finite
        if metric not in budgets.ignore_missing:
            reasons.loc[missing] += f"{metric}=NaN/Inf; "
        negative = finite & (values < 0)
        over = finite & (values > threshold)
        for mask, op, bound in ((negative, "<", 0.0), (over, ">", threshold)):
            if mask.any():
                number = values.loc[mask].astype(str)
                reasons.loc[mask] += (
                    metric + ": " + number + f" {op} {bound:g} ({unit}); "
                )
    reasons.loc[(applied == 0) & (reasons == "")] = "no evaluable budgets"
    data["fair_reasons"] = reasons.str.rstrip("; ")
    data["fair_pass"] = (data["fair_reasons"] == "").astype(bool)
    keep = [
        key for key in data.columns if key not in {*UNITS, "fair_pass", "fair_reasons"}
    ]
    ordered = data[[*keep, *UNITS, "fair_pass", "fair_reasons"]]
    failures = (
        ordered.loc[~ordered["fair_pass"], "fair_reasons"].drop_duplicates().tolist()
    )
    return FairnessResult(not failures, failures, ordered)


def log_compliance(result: FairnessResult) -> None:
    logger = logging.getLogger(__name__)
    if result.passed:
        logger.info(
            "Resource budgets passed for all %d observations",
            len(result.details),
        )
    else:
        logger.warning(
            "Resource budget failures: %s. See %s",
            " | ".join(result.reasons),
            GUIDE,
        )
