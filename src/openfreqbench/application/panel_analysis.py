"""Block-level inference for the 40-condition paired panel."""

from __future__ import annotations

from itertools import combinations
from typing import Any

import numpy as np

from openfreqbench.application.panel_signals import BLOCKS, CONDITIONS, PRIMARY, Array
from openfreqbench.metrics.panel import paired

Row = dict[str, Any]
FAMILIES = tuple(dict.fromkeys(CONDITIONS[k].family for k in PRIMARY))
CONTROLS = {
    "F35 - F34": ("F35", "F34"),
    "N01 - F34": ("N01", "F34"),
    "N02 - F34": ("N02", "F34"),
    "N03 - F34": ("N03", "F34"),
    "H01 - F34": ("H01", "F34"),
    "H02 - F32": ("H02", "F32"),
    "F26 - F27": ("F26", "F27"),
    "F28 - F27": ("F28", "F27"),
    "F29 - F27": ("F29", "F27"),
    "F30 - F27": ("F30", "F27"),
    "F34 - F38": ("F34", "F38"),
}


def weighted_blocks(scores: dict[str, Array]) -> dict[str, Array]:
    """Keep the common block index when changing condition weights."""
    if any(scores[k].shape != (BLOCKS, 16) for k in PRIMARY):
        raise ValueError("Expected paired 60 by 16 blocks")
    groups = {
        label: np.mean(
            [scores[k] for k in PRIMARY if CONDITIONS[k].family == label],
            axis=0,
        )
        for label in FAMILIES
    }
    return {
        "equal_cases": np.mean([scores[k] for k in PRIMARY], axis=0),
        "equal_families": np.mean(list(groups.values()), axis=0),
        **groups,
    }


def _infer(labels: list[Row], x: Array) -> list[Row]:
    """Withhold all pooled estimates where any contributing block failed."""
    mean, low, hi, se = paired(x)
    counts = np.isfinite(x).sum(axis=0)
    return [
        {
            **label,
            "eligible": int(counts[i]),
            "status": "ok" if counts[i] == BLOCKS else "withheld",
            "mean_mhz": float(mean[i]),
            "lo95": float(low[i]),
            "hi95": float(hi[i]),
            "mcse_mhz": float(se[i]),
        }
        for i, label in enumerate(labels)
    ]


def summarize_effects(
    methods: list[str],
    scores: dict[str, dict[str, Array]],
) -> dict[str, list[Row]]:
    """Compute all 120 contrasts, stratified scores, and matched interventions."""
    if len(methods) != 16 or len(set(methods)) != 16:
        raise ValueError("Expected the 16 distinct panel method identities")
    tables: dict[str, list[Row]] = {"methods": [], "pairs": [], "contrasts": []}
    ia, ib = np.array(list(combinations(range(16), 2))).T
    for window in ("post", "onset"):
        cells = {case: data[window] for case, data in scores.items()}
        aggregates = weighted_blocks(cells)
        for scope, x in aggregates.items():
            labels = [
                dict(scope=scope, window=window, estimator=name) for name in methods
            ]
            tables["methods"].extend(_infer(labels, x))
        for scope in ("equal_cases", "equal_families", *PRIMARY):
            x = aggregates[scope] if scope in aggregates else cells[scope]
            labels = [
                dict(scope=scope, window=window, a=methods[i], b=methods[j])
                for i, j in zip(ia, ib, strict=True)
            ]
            tables["pairs"].extend(_infer(labels, x[:, ia] - x[:, ib]))
        contrasts = {label: cells[a] - cells[b] for label, (a, b) in CONTROLS.items()}
        # Factorial contrasts in RMSE space, with a ramp-only reference.
        contrasts["sag x DC"] = (
            cells["F37"] - cells["F39"] - cells["F40"] + cells["F01"]
        )
        contrasts["jump x sag/DC"] = (
            cells["F34"] - cells["F36"] - cells["F37"] + cells["F01"]
        )
        for name, x in contrasts.items():
            labels = [dict(contrast=name, window=window, estimator=m) for m in methods]
            tables["contrasts"].extend(_infer(labels, x))
    return tables


def summarize_case(case: str, methods: list[str], data: dict[str, Array]) -> list[Row]:
    result = []
    for i, method in enumerate(methods):
        row: Row = {
            "case": case,
            "estimator": method,
            "eligible": int(np.isfinite(data["post"][:, i]).sum()),
            "dwell_observed": int(np.isfinite(data["recovery_ms"][:, i]).sum()),
        }
        for name, matrix in data.items():
            v = matrix[:, i]
            if name == "recovery_ms":
                # Describe observed starts only. Keep the denominator explicit.
                valid = v[np.isfinite(v)]
                row["dwell_median_ms"] = (
                    float(np.median(valid)) if valid.size else np.nan
                )
            else:
                row[name] = float(
                    np.min(v) if name.endswith(("_shared", "_coverage")) else v.mean(),
                )
        for name in ("post", "onset"):
            column = data[name][:, i]
            row[name + "_p50"] = float(np.median(column))
            row[name + "_p95"] = float(np.percentile(column, 95))
            row[name + "_worst"] = float(np.max(column))
        result.append(row)
    return result
