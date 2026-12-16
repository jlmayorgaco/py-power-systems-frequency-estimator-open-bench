"""Notebook API for fitting grouped complexity profiles from tabular data."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pandas as pd

from openfreqbench.profiling.complexity import ProfileSource, fit_complexity


def fit_complexity_table(
    data: pd.DataFrame | Any,
    group_by: str | Sequence[str],
    *,
    input_size_col: str = "input_size",
    tte_col: str = "tte_ns",
    source_col: str = "source",
    source: ProfileSource | None = None,
) -> Any:
    """Fit one model per group for pandas or Polars input.

    The output uses the same dataframe engine as the input. If the table has a
    ``source`` column, each group must contain one provenance only. Otherwise
    callers must pass ``source="measured"`` or ``source="synthetic"``.
    """
    engine = type(data).__module__.split(".", maxsplit=1)[0]
    if engine == "pandas" and isinstance(data, pd.DataFrame):
        columns = list(data.columns)
        records = data.to_dict(orient="records")
    elif engine == "polars" and hasattr(data, "to_dicts"):
        columns = list(data.columns)
        records = data.to_dicts()
    else:
        raise TypeError("data must be a pandas or Polars DataFrame")
    keys = [group_by] if isinstance(group_by, str) else list(group_by)
    if not keys or any(not isinstance(key, str) or not key for key in keys):
        raise ValueError("group_by must name at least one column")
    required = [*keys, input_size_col, tte_col]
    if any(name not in columns for name in required):
        missing = [name for name in required if name not in columns]
        raise ValueError(f"missing required complexity columns: {missing}")
    has_source = source_col in columns
    if not has_source and source is None:
        raise ValueError("source is required when the table has no provenance column")

    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for record in records:
        group_key = tuple(record[name] for name in keys)
        if any(
            value is None or (isinstance(value, float) and pd.isna(value))
            for value in group_key
        ):
            raise ValueError("grouping columns cannot contain null values")
        groups.setdefault(group_key, []).append(record)

    output: list[dict[str, Any]] = []
    for group_key, group_records in groups.items():
        row_sources = (
            {record.get(source_col) for record in group_records}
            if has_source
            else {source}
        )
        if len(row_sources) != 1 or None in row_sources:
            raise ValueError(f"group {group_key!r} mixes or omits profile provenance")
        actual_source = next(iter(row_sources))
        if actual_source not in ("measured", "synthetic"):
            raise ValueError(
                f"group {group_key!r} has unsupported source {actual_source!r}",
            )
        if source is not None and actual_source != source:
            raise ValueError(
                f"group {group_key!r} source does not match requested source",
            )
        fit = fit_complexity(
            [record[input_size_col] for record in group_records],
            [record[tte_col] for record in group_records],
            estimator=str(group_key[0]),
            source=actual_source,
        )
        output.append({**dict(zip(keys, group_key, strict=True)), **fit.as_dict()})
    if not output:
        raise ValueError("complexity table must contain at least one row")
    if engine == "pandas":
        return pd.DataFrame(output)
    import polars as pl

    return pl.DataFrame(output)
