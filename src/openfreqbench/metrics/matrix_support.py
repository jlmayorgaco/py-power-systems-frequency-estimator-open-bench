"""Read-only summaries of verified exploratory matrix support."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import groupby
from statistics import mean
from typing import Any

Row = dict[str, Any]


def summarize_support(plan: Row, rows: list[Row]) -> Row:
    """Summarize verified rows by scenario and seed.

    Common counts in the source describe scored methods only. Strict support
    additionally requires every planned method to have a score in every group.
    Call only after verifying the matrix.
    """
    methods: list[str] = plan["methods"]
    scenarios = []
    for scenario, scenario_rows in groupby(rows, key=lambda r: r["scenario"]):
        groups = []
        hashes: dict[str, list[int]] = defaultdict(list)
        marginal = {m: {"samples": 0, "rmse_groups": 0} for m in methods}
        for seed, seed_rows in groupby(scenario_rows, key=lambda r: r["seed"]):
            group = list(seed_rows)
            scored = [r for r in group if r["status"] == "scored"]
            missing = [r["method"] for r in group if r["status"] != "scored"]
            input_id = next(
                (r["input_sha256"] for r in group if "input_sha256" in r),
                None,
            )
            if input_id is not None:
                hashes[input_id].append(seed)
            common = scored[0]["common_samples"] if scored else 0
            samples = group[0].get("samples", 0)
            for row in scored:
                item = marginal[row["method"]]
                item["samples"] += row["scored_samples"]
                item["rmse_groups"] += 1
            groups.append(
                {
                    "seed": seed,
                    "input_sha256": input_id,
                    "samples": samples,
                    "scored_methods": [r["method"] for r in scored],
                    "missing_methods": missing,
                    "statuses": {r["method"]: r["status"] for r in group},
                    "marginal_samples": {
                        r["method"]: r.get("scored_samples", 0) for r in group
                    },
                    "scored_common_samples": common,
                    "scored_overlap": (
                        "empty"
                        if not common
                        else "full" if common == samples else "partial"
                    ),
                    "strict_common_samples": common if not missing else 0,
                    "strict_supported": bool(common and not missing),
                },
            )
        repeats = {h: seeds for h, seeds in hashes.items() if len(seeds) > 1}
        complete = all(g["strict_supported"] for g in groups)
        # Repeated inputs are reported and block the descriptive paired effect.
        reasons = [
            reason
            for reason, blocked in (
                ("single_method", len(methods) < 2),
                ("incomplete_support", not complete),
                ("repeated_inputs", bool(repeats)),
            )
            if blocked
        ]
        eligible = not reasons
        effects = None
        if eligible:
            baseline = methods[0]
            by_seed = [
                {r["method"]: r["common_rmse_hz"] for r in group}
                for _, group in groupby(
                    (r for r in rows if r["scenario"] == scenario),
                    key=lambda r: r["seed"],
                )
            ]
            effects = {
                "baseline": baseline,
                "mean_paired_rmse_difference_hz": {
                    m: mean(g[m] - g[baseline] for g in by_seed) for m in methods
                },
            }
        scenarios.append(
            {
                "scenario": scenario,
                "planned_groups": len(groups),
                "planned_methods": methods,
                "status_counts": dict(
                    Counter(r["status"] for r in rows if r["scenario"] == scenario),
                ),
                "invalid_or_failed_groups": sum(
                    any(
                        s in ("invalid", "method_error", "case_error")
                        for s in g["statuses"].values()
                    )
                    for g in groups
                ),
                "unavailable_groups": sum(
                    "unavailable" in g["statuses"].values() for g in groups
                ),
                "empty_scored_overlap_groups": sum(
                    g["scored_overlap"] == "empty" for g in groups
                ),
                "partial_scored_overlap_groups": sum(
                    g["scored_overlap"] == "partial" for g in groups
                ),
                "strict_supported_groups": sum(g["strict_supported"] for g in groups),
                "marginal": marginal,
                "scored_common_samples": sum(
                    g["scored_common_samples"] for g in groups
                ),
                "strict_common_samples": sum(
                    g["strict_common_samples"] for g in groups
                ),
                "repeated_input_hashes": repeats,
                "effect_status": "available" if eligible else "withheld",
                "effect": effects,
                "withheld_reasons": reasons,
                "groups": groups,
            },
        )
    return {"schema": "ofb-matrix-support-v1", "scenarios": scenarios}
