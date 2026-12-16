"""Vectorized aggregates for externally measured FE/RFE and deadline outcomes."""

from __future__ import annotations

import math
from typing import Any, cast

import numpy as np
import pandas as pd

_ERROR_COLUMNS = ("fe_hz", "rfe_hz_per_s")
_DEADLINE_COLUMNS = ("latency_s", "deadline_s")
_GROUP_CANDIDATES = (
    "profile_id",
    "scenario_id",
    "severity",
    "estimator_id",
    "window",
    "hardware_id",
    "policy",
)


def _validate_frame(frame: pd.DataFrame, required: tuple[str, ...]) -> None:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("Expected a pandas DataFrame")
    missing = set(required) - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")


def _groups(frame: pd.DataFrame) -> list[str]:
    return [column for column in _GROUP_CANDIDATES if column in frame.columns]


def _numeric_column(
    frame: pd.DataFrame,
    column: str,
) -> np.ndarray[Any, np.dtype[np.float64]]:
    try:
        values = pd.to_numeric(frame[column], errors="raise").to_numpy(
            dtype=np.float64,
            na_value=np.nan,
        )
        return cast(np.ndarray[Any, np.dtype[np.float64]], values)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Column {column!r} must contain numeric values or nulls",
        ) from exc


def percentile_metrics(frame: pd.DataFrame) -> pd.DataFrame:
    """Compute p50/p95 for measured FE [Hz] and RFE [Hz/s], grouped by context.

    Values are taken only from the supplied columns; this routine does not
    infer frequency or RoCoF errors from prediction/reference traces.
    """
    _validate_frame(frame, _ERROR_COLUMNS)
    group_columns = _groups(frame)
    working = frame.copy()
    for column in _ERROR_COLUMNS:
        working[column] = _numeric_column(frame, column)
    groups = (
        working.groupby(group_columns, dropna=False, sort=True, observed=False)
        if group_columns
        else [((), working)]
    )
    rows: list[dict[str, Any]] = []
    for key, block in groups:
        key_values = key if isinstance(key, tuple) else (key,)
        identity = dict(zip(group_columns, key_values, strict=True))
        for metric in _ERROR_COLUMNS:
            values = block[metric].to_numpy(dtype=np.float64)
            finite = values[np.isfinite(values)]
            if finite.size:
                p50, p95 = np.percentile(finite, [50, 95], method="linear")
                status = "ok"
            else:
                p50 = p95 = None
                status = "no_data"
            rows.append(
                {
                    **identity,
                    "metric": metric,
                    "p50": (
                        None
                        if p50 is None or not math.isfinite(float(p50))
                        else float(p50)
                    ),
                    "p95": (
                        None
                        if p95 is None or not math.isfinite(float(p95))
                        else float(p95)
                    ),
                    "n_valid": int(finite.size),
                    "unit": "Hz" if metric == "fe_hz" else "Hz/s",
                    "status": status,
                },
            )
    return pd.DataFrame(
        rows,
        columns=[*group_columns, "metric", "p50", "p95", "n_valid", "unit", "status"],
    )


def deadline_score(frame: pd.DataFrame, *, inclusive: bool = True) -> pd.DataFrame:
    """Summarize on-time measurements; equality meets only an inclusive deadline.

    Rows without both finite latency and deadline remain outside the scored
    denominator. Both inputs are measured in seconds.
    """
    _validate_frame(frame, _DEADLINE_COLUMNS)
    if type(inclusive) is not bool:
        raise ValueError("inclusive must be a boolean")
    group_columns = _groups(frame)
    latency = _numeric_column(frame, "latency_s")
    deadline = _numeric_column(frame, "deadline_s")
    valid = np.isfinite(latency) & np.isfinite(deadline)
    if np.any(deadline[valid] < 0) or np.any(latency[valid] < 0):
        raise ValueError("Latency and deadline values must be nonnegative seconds")
    on_time = latency <= deadline if inclusive else latency < deadline
    working = (
        frame[group_columns].copy()
        if group_columns
        else pd.DataFrame({"_all": np.zeros(len(frame), dtype=np.int8)})
    )
    working["_valid"] = valid
    working["_on_time"] = on_time & valid
    grouper: Any = group_columns if group_columns else "_all"
    rows: list[dict[str, Any]] = []
    for key, block in working.groupby(grouper, dropna=False, sort=True, observed=False):
        key_values = key if isinstance(key, tuple) else (key,)
        identity = dict(zip(group_columns, key_values, strict=True))
        count = int(block["_valid"].sum())
        timely = int(block["_on_time"].sum())
        rows.append(
            {
                **identity,
                "n_total": len(block),
                "n_scored": count,
                "n_on_time": timely,
                "deadline_score": timely / count if count else None,
                "inclusive": inclusive,
                "latency_unit": "s",
                "status": "ok" if count else "no_data",
            },
        )
    return pd.DataFrame(
        rows,
        columns=[
            *group_columns,
            "n_total",
            "n_scored",
            "n_on_time",
            "deadline_score",
            "inclusive",
            "latency_unit",
            "status",
        ],
    )
